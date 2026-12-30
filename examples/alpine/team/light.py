"""Light the extension and prepare a packed *study* copy. Keep camera and vehicle animation intact."""
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from dressing import dress
from bvl import assembly
from bvl.scenes.audit import delivery_errors
from bvl.storage import write_json


def main(dest):
    scene = bpy.context.scene
    assembly.check(Path(bpy.data.filepath).parent)
    if dest.exists() or dest.suffix != '.blend' or dest.with_suffix('.json').exists():
        raise ValueError('需要新的 .blend 目标')
    scene.frame_set(115)
    terrain = dress(scene)
    # Keep the tunnel entrance lights intact. Lower only the receding row.
    emitter = scene.objects['Tungsten globe'].active_material.copy()
    for node in emitter.node_tree.nodes:
        if node.type == 'BSDF_PRINCIPLED':
            node.inputs['Emission Strength'].default_value *= .34
        elif node.type == 'EMISSION':
            node.inputs['Strength'].default_value *= .34
    bulb = scene.objects['Amber sconce'].data.copy()
    bulb.energy *= .68
    for i in range(13):
        globe = scene.objects[f'bvl.bore.globe-{i:02}']
        globe.data.materials[0] = emitter
        lamp = bpy.data.objects.new(f'Gallery sconce {i:02}',bulb)
        scene.collection.objects.link(lamp)
        lamp.parent = globe.parent
        lamp.location = globe.location + Vector((0,.145,-.047))
        for f,hidden in [(80,True),(81,False),(133,True)]:
            lamp.hide_render = hidden
            lamp.keyframe_insert(data_path='hide_render',frame=f)
    scene.render.resolution_x, scene.render.resolution_y = 960,480
    scene.cycles.samples = 8
    scene.cycles.use_denoising = True
    scene.cycles.seed = 17
    scene.cycles.use_animated_seed = False
    events = {}
    for f in (49,80,81,107,115,132,133,214):
        scene.frame_set(f)
        for o in scene.objects:
            if o.name.startswith(('bvl.bore.', 'bvl.fittings.', 'Gallery sconce ')):
                assert o.hide_render != (81 <= f <= 132), (o.name,f)
        if f in (81,107,115,132):
            def aperture(x):
                camera = scene.camera
                def uv(z):
                    return world_to_camera_view(scene,camera,Vector((x,0,z)))
                return abs(uv(6.09).y-uv(0).y)
            events[str(f)] = dict(camera=scene.camera.name, previous=aperture(0),
                                  extended=aperture(-54))
    # This is a centreline projection, not segmentation or a measurement of visible pixels.
    scene.frame_set(1)
    errors = delivery_errors(bpy,scene)
    if errors:
        raise ValueError(errors)
    if 'FINISHED' not in bpy.ops.wm.save_as_mainfile(filepath=str(dest),compress=True):
        raise RuntimeError('保存试制工程失败')
    write_json(dest.with_suffix('.json'),dict(centreline_height=events,terrain=terrain,first=81,last=132,
               dimensions=[960,480],samples=8,seed=17))


if __name__ == '__main__':
    main(Path(sys.argv[-1]).resolve())
