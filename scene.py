"""Blender entrypoint. Arguments after -- are TARGET.blend and optional SPEC.json."""
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bvl.scenes import cinematography, layout, orrery, sets, studio, validate, wheel


def build(target, shot):
    validate(shot)
    if target.exists() or target.is_symlink():
        raise FileExistsError(target)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = shot['frames']
    scene.render.fps = shot['fps']
    scene.render.resolution_x = shot['width']
    scene.render.resolution_y = shot['height']
    scene.render.resolution_percentage = 100
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = shot['samples']
    scene.cycles.max_bounces = 3
    scene.cycles.use_denoising = True
    scene.cycles.device = 'GPU'
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '8'
    scene.render.filepath = '//frames/frame_####'
    scene.world = bpy.data.worlds.new('Studio sky')
    scene.world.color = (0.18, 0.23, 0.32)
    if shot['scene'] in layout.SETS:
        sets.build(scene, shot, target.parents[2])
    else:
        colors = studio.palette(shot.get('palette', 'brass'))
        studio.studio(scene, colors[-1], shot.get('lighting', 'studio'))
        {'wheel': wheel, 'orrery': orrery}[shot['scene']].build(shot, colors)
        if 'cinema' in shot:
            anchors = {obj.name: obj for obj in scene.objects}
            anchors['subject'] = anchors['Sun' if shot['scene'] == 'orrery' else 'Centre']
            cinematography.apply(scene, shot, anchors)
        else:
            studio.camera(scene, shot)
        if 'atelier' in shot:
            from bvl.scenes import atelier
            atelier.enhance(scene, shot, colors)
    scene.frame_set(1)
    scene.camera.select_set(True)
    bpy.context.view_layer.objects.active = scene.camera
    bpy.ops.wm.save_as_mainfile(filepath=str(target.absolute()), compress=True)


args = sys.argv[sys.argv.index('--') + 1:]
if len(args) == 1:
    # lab.py's original, fixed LAN smoke test.
    spec = dict(scene='wheel', frames=48, fps=24, width=960, height=540, samples=6)
elif len(args) == 2:
    spec = json.loads(Path(args[1]).read_text(encoding='utf-8'))
else:
    raise ValueError('Usage: blender -b -P scene.py -- TARGET.blend [SPEC.json]')
build(Path(args[0]), spec)
