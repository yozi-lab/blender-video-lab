"""Trusted assembly builder and procedural material library. Import inside Blender."""
from pathlib import Path
import sys

import bpy
from mathutils import Vector

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bvl.parts import PRESETS
from bvl.scenes.audit import delivery_errors
from bvl.scenes.parts import box, disc
from bvl.storage import read_json, write_json


def material(preset):
    """Local metre coordinates. Apply object scale before reusing these on other models."""
    color, metal, roughness, period, height = PRESETS[preset]
    name = 'BVL / ' + preset
    old = bpy.data.materials.get(name)
    if old and old.get('preset') == preset:
        return old
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat['preset'] = preset
    mat['period_m'] = period
    mat['bump_m'] = height
    mat.diffuse_color = (*color, 1)
    tree = mat.node_tree
    bsdf = tree.nodes.get('Principled BSDF')
    bsdf.location = (340,100)
    bsdf.inputs['Metallic'].default_value = metal
    tree.nodes.get('Material Output').location = (710,100)

    def node(kind, x, y):
        n = tree.nodes.new('ShaderNode'+kind)
        n.location = x,y
        return n

    link = tree.links.new
    coord = node('TexCoord',-1080,30)
    def noise(scale, y):
        n = node('TexNoise',-820,y)
        n.inputs['Scale'].default_value = scale
        n.inputs['Detail'].default_value = 5
        link(coord.outputs['Object'],n.inputs['Vector'])
        return n.outputs['Fac']
    variation = noise(1/period,220)
    grain = noise(8/period,-190)
    ramp = node('ValToRGB',-520,330)
    contrast = {'wet_stone':.39,'brass':.22,'steel':.21,'snow':.07}.get(preset,.13)
    for i,stop in enumerate(ramp.color_ramp.elements):
        stop.position = (.28,.72)[i]
        stop.color = (*[c*(1+contrast*(2*i-1)) for c in color],1)
    link(variation,ramp.inputs[0])
    link(ramp.outputs[0],bsdf.inputs['Base Color'])
    wet = node('MapRange',-480,0)
    for k,v in enumerate((.29,.71,*roughness),1):
        wet.inputs[k].default_value = v
    link(variation,wet.inputs[0])
    link(wet.outputs[0],bsdf.inputs['Roughness'])
    micro = node('Bump',-480,-315)
    micro.inputs['Distance'].default_value = height*.18
    micro.inputs['Strength'].default_value = .48
    link(grain,micro.inputs['Height'])
    bump = node('Bump',-85,-104)
    bump.inputs['Distance'].default_value = height
    bump.inputs['Strength'].default_value = .52
    link(variation,bump.inputs['Height'])
    link(micro.outputs['Normal'],bump.inputs['Normal'])
    link(bump.outputs['Normal'],bsdf.inputs['Normal'])
    if preset in ('wet_stone','lacquer'):
        bsdf.inputs['Coat Weight'].default_value = .61
        bsdf.inputs['Coat IOR'].default_value = 1.333 if preset=='wet_stone' else 1.48
        bsdf.inputs['Coat Roughness'].default_value = .16 if preset=='wet_stone' else .12
        link(bump.outputs['Normal'],bsdf.inputs['Coat Normal'])
    if preset=='snow':
        bsdf.inputs['Subsurface Weight'].default_value = .23
        bsdf.inputs['Subsurface Scale'].default_value = .003
    return mat


def _studio(scene, parts):
    low = Vector([min(p['world'][i]-p['size'][i]/2 for p in parts.values()) for i in range(3)])
    high = Vector([max(p['world'][i]+p['size'][i]/2 for p in parts.values()) for i in range(3)])
    center, extent = (low+high)/2, (high-low).length
    def position(o, offset):
        scene.collection.objects.link(o)
        o.location = center+Vector(offset)*extent
        o.rotation_euler = (center-o.location).to_track_quat('-Z','Y').to_euler()
    cam = bpy.data.objects.new('Studio',bpy.data.cameras.new('Studio'))
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = 1.12*extent
    cam.data.clip_start = extent*.01
    cam.data.clip_end = extent*10
    position(cam,(1.7,-2.6,1.28))
    scene.camera = cam
    for label, offset, rgb, watts in [
            ('Key',(-1.1,-1.8,2.5),(1,.81,.64),210),
            ('Rim',(1,1.4,1.5),(.63,.76,1),170),
            ('Fill',(1.8,-.82,.6),(.83,.91,1),76)]:
        data = bpy.data.lights.new(label,'AREA')
        data.energy, data.color, data.size = watts*extent**2, rgb, extent*1.4
        position(bpy.data.objects.new(label,data),offset)
    scene.world = bpy.data.worlds.new('Slate')
    scene.world.color = (.046,.059,.076)
    scene.render.engine = 'CYCLES'
    scene.render.resolution_x = scene.render.resolution_y = 800
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '8'
    scene.render.filepath = '//preview'
    scene.frame_start = scene.frame_end = 1
    scene.unit_settings.system = 'METRIC'
    scene.cycles.samples = 16


def _open(path):
    bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
    scene = bpy.context.scene
    errors = delivery_errors(bpy,scene)
    if errors:
        raise ValueError('、'.join(errors))
    return scene


def _build(folder, job):
    if job['remove']:
        scene = _open(folder/'base.blend')
        for key in reversed(job['remove']):
            bpy.data.objects.remove(scene.objects['part.'+key],do_unlink=True)
        for o in list(scene.objects):
            if o.type in ('CAMERA','LIGHT'):
                bpy.data.objects.remove(o,do_unlink=True)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
    for key in job['make']:
        p = job['parts'][key]
        size = p['size']
        parent = scene.objects['part.'+p['parent']] if p['parent'] else None
        loc = Vector(p['world'])
        if parent:
            loc -= Vector(job['parts'][p['parent']]['world'])
        tail = (loc,material(p['material']),parent,p['bevel'])
        name = 'part.'+key
        if p['shape']=='box':
            o = box(name,size,*tail)
        else:
            o = disc(name,size[0]/2,size[2],*tail)
        o['part_id'] = key
        o['dimensions_m'] = size
    _studio(scene,job['parts'])
    bpy.data.orphans_purge(do_recursive=True)
    if 'FINISHED' not in bpy.ops.wm.save_as_mainfile(filepath=str(folder/'scene.blend'),compress=True):
        raise RuntimeError('未写入工程')


def _inspect(folder):
    scene = _open(folder/'scene.blend')
    graph = bpy.context.evaluated_depsgraph_get()
    result = {}
    for source in scene.objects:
        if source.type != 'MESH':
            continue
        key = source['part_id']
        if key in result or source.name!='part.'+key or source.hide_render:
            raise ValueError('零件名称、唯一性或可见性不符')
        obj = source.evaluated_get(graph)
        vertices = [obj.matrix_world @ v.co for v in obj.data.vertices]
        lo = [min(v[i] for v in vertices) for i in range(3)]
        hi = [max(v[i] for v in vertices) for i in range(3)]
        result[key] = dict(world=[(a+b)/2 for a,b in zip(lo,hi)],size=[b-a for a,b in zip(lo,hi)],
                           parent=source.parent['part_id'] if source.parent else None,
                           material=source.active_material['preset'],faces=len(obj.data.polygons))
    write_json(folder/'measured.json',result)


if __name__ == '__main__':
    mode, dest = sys.argv[sys.argv.index('--')+1:]
    folder = Path(dest)
    if mode=='build':
        _build(folder,read_json(folder/'job.json'))
    elif mode=='inspect':
        _inspect(folder)
    else:
        raise ValueError(mode)
