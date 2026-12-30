"""Import only frozen static models and explicitly registered image maps."""
import math

import bpy
from mathutils import Euler, Matrix, Vector

from .. import assets
from ..storage import child
from .layout import references
from .parts import material


class Media:
    def __init__(self, run, shot):
        self.root = run
        self.records = assets.verify(run, references(shot))
        self.surfaces = {}
        self.prototypes = {}
        self.extents = {}

    def file(self, ref, role):
        return child(self.root, 'assets', ref, self.records[ref]['files'][role]['file'])

    def image(self, ref, role):
        path = self.file(ref, role)
        image = bpy.data.images.load(str(path), check_existing=True)
        image.colorspace_settings.name = self.records[ref]['files'][role]['color_space']
        # Blender decodes a newly loaded file lazily when dimensions are requested.
        if min(image.size) <= 0 or not image.has_data:
            raise ValueError(f'无法解码贴图 {ref}/{role}')
        if not image.packed_files:
            image.pack()
        return image

    def surface(self, ref):
        if ref in self.surfaces:
            return self.surfaces[ref]
        mat = material(ref, (.18,.18,.18))
        tree = mat.node_tree
        bsdf = tree.nodes.get('Principled BSDF')
        for i, role in enumerate(self.records[ref]['files']):
            tex = tree.nodes.new('ShaderNodeTexImage')
            tex.image = self.image(ref, role)
            tex.location = (-840, 300 - i*300)
            value = tex.outputs['Color']
            if role == 'normal':
                normal = tree.nodes.new('ShaderNodeNormalMap')
                normal.location = (-500, tex.location.y)
                tree.links.new(value, normal.inputs['Color'])
                value = normal.outputs['Normal']
            tree.links.new(value, bsdf.inputs[role.replace('_',' ').title()])
        self.surfaces[ref] = mat
        return mat

    def world(self, scene, env):
        world = scene.world
        world.use_nodes = True
        tree = world.node_tree
        bg = tree.nodes.get('Background')
        texture = tree.nodes.new('ShaderNodeTexEnvironment')
        texture.image = self.image(env['hdri'], 'hdri')
        texture.location = (-470, 0)
        coords = tree.nodes.new('ShaderNodeTexCoord')
        coords.location = (-1020,0)
        mapping = tree.nodes.new('ShaderNodeMapping')
        mapping.location = (-740,0)
        mapping.inputs['Rotation'].default_value[2] = math.radians(env.get('rotation_deg',0))
        tree.links.new(coords.outputs['Generated'], mapping.inputs['Vector'])
        tree.links.new(mapping.outputs['Vector'], texture.inputs['Vector'])
        tree.links.new(texture.outputs['Color'], bg.inputs['Color'])
        bg.inputs['Strength'].default_value = env.get('strength',1)

    def _import(self, scene, ref):
        path = self.file(ref, 'model')
        before = set(bpy.data.objects)
        if path.suffix == '.glb':
            if 'FINISHED' not in bpy.ops.import_scene.gltf(filepath=str(path), import_pack_images=True):
                raise ValueError(f'无法导入 {ref}')
        else:
            name = self.records[ref]['collection']
            with bpy.data.libraries.load(str(path), link=False) as (available, requested):
                if name not in available.collections:
                    raise ValueError(f'{ref} 缺少集合 {name}')
                requested.collections = [name]
            scene.collection.children.link(requested.collections[0])
        if any(block.library for block in bpy.data.user_map()) or bpy.data.texts:
            raise ValueError(f'{ref} 含链接库或文本脚本')
        if path.suffix == '.blend':
            # Appended meshes and collections retain weak source-library
            # references even with link=False. Native copies clear those paths.
            for block in list(bpy.data.user_map()):
                if block.library_weak_reference:
                    local = block.copy()
                    block.user_remap(local)
                    block.use_fake_user = False
            bpy.data.orphans_purge(do_recursive=True)
        imported = [obj for obj in bpy.data.objects if obj not in before]
        if any(im.source in {'FILE','TILED','SEQUENCE','MOVIE'} and not im.packed_files
               for im in bpy.data.images):
            raise ValueError(f'{ref} 依赖未打包的图像')
        for obj in imported:
            if (obj.type not in {'MESH','EMPTY'} or obj.name.startswith('__BVL__')
                    or obj.instance_collection or obj.constraints or obj.animation_data
                    or obj.parent and obj.parent not in imported):
                raise ValueError(f'{ref} 仅允许静态网格及其空物体层级，请先整理对象 {obj.name}')
        if not any(obj.type == 'MESH' and not obj.hide_render for obj in imported):
            raise ValueError(f'{ref} 没有可用网格')
        bpy.context.view_layer.update()
        return imported

    def _hierarchy(self, scene, key):
        ref, surface = key
        if key in self.prototypes:
            original, roots = self.prototypes[key]
            copies = {obj: obj.copy() for obj in original}
            for obj, clone in copies.items():
                scene.collection.objects.link(clone)
                clone.parent = copies.get(obj.parent)
                if obj in roots:
                    clone.matrix_world = roots[obj]
            bpy.context.view_layer.update()
            return list(copies.values())
        objects = self._import(scene, ref)
        if surface:
            for obj in objects:
                if obj.type != 'MESH':
                    continue
                if not obj.data.uv_layers:
                    raise ValueError(f'{ref} 无 UV，不能覆盖 PBR 材质')
                obj.data = obj.data.copy()
                obj.data.materials.clear()
                obj.data.materials.append(self.surface(surface))
        self.prototypes[key] = objects, {o:o.matrix_world.copy() for o in objects if not o.parent}
        return objects

    def _bounds(self, key, objects, rot):
        if key not in self.extents:
            import numpy as np
            dg = bpy.context.evaluated_depsgraph_get()
            lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
            for obj in objects:
                if obj.type != 'MESH' or obj.hide_render:
                    continue
                ob = obj.evaluated_get(dg)
                vertices = ob.data.vertices
                if not len(vertices):
                    continue
                local = np.empty((len(vertices),3),dtype=np.float32)
                vertices.foreach_get('co',local.ravel())
                m = np.asarray(rot @ ob.matrix_world)
                points = local @ m[:3,:3].T + m[:3,3]
                lo = np.minimum(lo, points.min(axis=0))
                hi = np.maximum(hi, points.max(axis=0))
            self.extents[key] = Vector(lo), Vector(hi)
        return self.extents[key]

    def place(self, scene, item, frames):
        ref = item['model']
        key = ref, item.get('material')
        objects = self._hierarchy(scene, key)
        angles = tuple(map(math.radians, item.get('rotation_deg', [0,0,0])))
        rot = Euler(angles).to_matrix().to_4x4()
        low, high = self._bounds((key,angles), objects, rot)
        size = high-low
        if size.z <= 1e-7 or not all(math.isfinite(x) for x in size):
            raise ValueError(f'{ref} 没有可用高度')
        unit = {'m':1,'cm':.01,'mm':.001}[self.records[ref]['unit']]
        scale = item['height_m']/size.z if 'height_m' in item else unit*item.get('scale',1)
        # Parent at the box centre. The declared location is its bottom centre in metres.
        anchor = bpy.data.objects.new('__BVL__'+item['id'], None)
        if anchor.name != '__BVL__'+item['id']:
            raise ValueError('物体名与保留锚点冲突')
        scene.collection.objects.link(anchor)
        base = Matrix.Scale(scale,4) @ Matrix.Translation(-(low+high)*.5) @ rot
        for obj in objects:
            if not obj.parent:
                transform = obj.matrix_world.copy()
                obj.parent = anchor
                obj.matrix_parent_inverse = Matrix.Identity(4)
                obj.matrix_basis = base @ transform
        rise = Vector((0,0,scale*size.z*.5))
        anchor.location = Vector(item.get('location',[0,0,0]))+rise
        if 'move_to' in item:
            anchor.keyframe_insert('location',frame=1)
            anchor.location = Vector(item['move_to'])+rise
            anchor.keyframe_insert('location',frame=frames)
        if 'turn_deg' in item:
            anchor.keyframe_insert('rotation_euler',index=2,frame=1)
            anchor.rotation_euler.z = math.radians(item['turn_deg'])
            anchor.keyframe_insert('rotation_euler',index=2,frame=frames)
        anchor['asset'] = ref
        anchor['asset_hash'] = self.records[ref]['sha256']
        return anchor, size*scale
