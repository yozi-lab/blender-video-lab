"""Blender-only material test stage. The controller supplies one private workspace."""
import math
from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bvl.scenes import parts, studio
from bvl.storage import child, read_json, write_json


def sample_ball():
    # Two turned grooves show a curve, a narrow bevel and a recessed face under the same light.
    bpy.ops.mesh.primitive_uv_sphere_add(segments=192, ring_count=144, radius=1,
                                         location=(0,0,1.18))
    obj = bpy.context.object
    obj.name = 'Surface'
    for vertex in obj.data.vertices:
        z = vertex.co.z
        depth = 0.0
        for center, radius in ((.51,.031),(.41,.012),(-.19,.022)):
            t = abs(z-center)/radius
            if t < 1:
                depth += radius*.72*(1+math.cos(math.pi*t))
        vertex.co *= 1-depth
    for poly in obj.data.polygons:
        poly.use_smooth = True
    for loop in obj.data.uv_layers.active.data:
        loop.uv.x *= 2
    obj.rotation_euler = (math.radians(14),math.radians(-28),0)
    obj.data.update()
    bpy.context.view_layer.update()
    return obj


def set_lighting(scene, grazing):
    # Keep camera and material constant. Raking light reveals small normal/roughness changes.
    scene.world.color = (.095,.105,.12) if not grazing else (.019,.023,.03)
    lights = [
        ('Key', (-3.2,-3.8,5.1), (3.0,4.0), 560, (1,.97,.93)),
        ('Fill', (3.8,-2.5,2.7), (1.4,3.4), 275, (.87,.94,1)),
        ('Rim', (1.3,2.0,4.6), (3.4,1.1), 410, (.84,.92,1)),
        ('Background', (-2,2,3.0), (2.8,1.8), 120, (.46,.65,1)),
    ]
    if grazing:
        lights = [
            ('Key', (-3.4,.4,3.3), (.36,3.6), 375, (1,.84,.64)),
            ('Fill', (1,-4.2,2.9), (3.6,3.6), 98, (.87,.93,1)),
            ('Rim', (3.2,1.5,2.5), (.55,3.9), 390, (.55,.78,1)),
            ('Background', (1.3,2.3,2.3), (3.1,1.6), 82, (.6,.75,1)),
        ]
    for name, pos, size, power, color in lights:
        lamp = scene.objects[name]
        lamp.location = pos
        lamp.data.shape = 'RECTANGLE'
        lamp.data.size, lamp.data.size_y = size
        lamp.data.energy, lamp.data.color = power, color
        studio.look(lamp, (0,5,1.7) if name=='Background' else (0,0,1.16))


def build(work, spec):
    scripts = child(ROOT,'.agents','skills','blender-pbr-materials','scripts')
    sys.path.insert(0,str(scripts))
    import build_pbr_material
    import smart_material
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new('Studio')
    scene.frame_end = 1
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 16
    scene.cycles.max_bounces = 8
    scene.cycles.use_denoising = True
    scene.view_settings.view_transform = 'AgX'
    scene.render.resolution_x, scene.render.resolution_y = 720,540
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '8'
    scene.render.use_stamp = False
    scene.render.use_stamp_filename = False
    scene.render.use_overwrite = False
    scene.render.filepath = '//preview.png'
    studio.studio(scene, parts.material('Slate',(.019,.028,.042),.12,.58),'studio')
    base = parts.material('Anodized base',(.038,.052,.069),.68,.25)
    trim = parts.material('Rim accent',(.45,.48,.50),.86,.24)
    parts.disc('Foot',1.035,.116,(0,0,.058),base,bevel=.024)
    parts.ring('Index ring',1.02,.008,.12,trim)
    parts.disc('Plate',1.002,.062,(0,0,.147),base,bevel=.016)
    parts.ring('Seat',.34,.034,.207,base)
    for i in range(72):
        a = i*math.tau/72
        parts.box('Mark',(.095 if i%6==0 else .036,.008,.003),
                  parts.at(.9,a,.179),trim,bevel=.001,spin=a)
    obj = sample_ball()
    paths = [str(child(work,'assets',spec['asset'],f)) for f in spec['maps'].values()]
    result = build_pbr_material.run(name='BVL_'+spec['name'],objects=[obj.name],
                                    preset=spec['preset'], color=spec['color'],
                                    textures=paths, tile=spec['tile'], dx_normal=spec['dx_normal'])
    mat = obj.active_material
    if not result['ok'] or mat.name != result['material']:
        raise RuntimeError('Material was not assigned')
    bsdf = next(n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED')
    if spec['roughness'] is not None:
        bsdf.inputs['Roughness'].default_value = spec['roughness']
        mat.roughness = spec['roughness']
    if any(spec['layers'].values()):
        applied = smart_material.run(objects=[obj.name], **spec['layers'])
        if not applied.get('ok') or mat.name not in applied['materials']:
            raise RuntimeError('Finish layer was not applied')
    for node in mat.node_tree.nodes:
        if node.type == 'TEX_IMAGE':
            image = node.image
            if not image.packed_file:
                image.pack()
            image.filepath = '//' + image.name
    mat.use_fake_user = True
    mat.asset_mark()
    bpy.ops.object.camera_add(location=(0,-7.15,3.25))
    scene.camera = bpy.context.object
    scene.camera.data.lens = 67
    studio.look(scene.camera,(0,0,.99))
    set_lighting(scene,False)
    target = child(work,'output','material.blend')
    if target.exists() or 'FINISHED' not in bpy.ops.wm.save_as_mainfile(
            filepath=str(target),compress=True,relative_remap=False):
        raise RuntimeError('Material save failed')


def inspect(work, spec):
    out = work/'output'
    scene = bpy.context.scene
    obj = scene.objects['Surface']
    mat = obj.active_material
    if (not mat.asset_data or mat.name != 'BVL_'+spec['name'] or bpy.data.libraries
            or bpy.data.texts or not scene.camera):
        raise ValueError('Unexpected objects or external data after reopening')
    nodes = mat.node_tree.nodes
    bsdf = next(n for n in nodes if n.type == 'BSDF_PRINCIPLED')
    output = next(n for n in nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output)
    if output.inputs['Surface'].links[0].from_node != bsdf:
        raise ValueError('Disconnected surface')
    maps = {}
    for node in nodes:
        if node.type != 'TEX_IMAGE':
            continue
        key = 'base_color' if node.label == 'basecolor' else node.label
        img = node.image
        color = 'sRGB' if key=='base_color' else 'Non-Color'
        if (key not in spec['maps'] or not img.packed_file or min(img.size)<=0
                or img.colorspace_settings.name != color or not node.outputs['Color'].is_linked):
            raise ValueError('Unpacked, incorrect or disconnected texture: ' + key)
        maps[key] = color
    if 'normal' in maps and bsdf.inputs['Normal'].links[0].from_node.type != 'NORMAL_MAP':
        raise ValueError('Missing normal conversion')
    layered = any(spec['layers'].values())
    if layered:
        for socket in ('Base Color','Metallic','Roughness'):
            if bsdf.inputs[socket].links[0].from_node.type != 'GROUP':
                raise ValueError('Missing finish layer: ' + socket)
        if 'TX_Curvature' not in obj.data.attributes:
            raise ValueError('Missing curvature')
    for style in ('neutral','grazing'):
        set_lighting(scene,style=='grazing')
        scene.render.filepath = str(out/(style+'.png'))
        if 'FINISHED' not in bpy.ops.render.render(write_still=True):
            raise RuntimeError('Preview failed')
    write_json(out/'inspection.json',dict(reopened=True,material=mat.name,
              packed_maps=sorted(maps), color_spaces=maps, layered=layered,
              preset=spec['preset'], dx_normal=spec['dx_normal'], samples=scene.cycles.samples))


if __name__ == '__main__':
    phase, path = sys.argv[sys.argv.index('--')+1:]
    folder = Path(path).resolve(strict=True)
    data = read_json(child(folder,'output','recipe.json'))
    {'build':build,'inspect':inspect}[phase](folder,data)
