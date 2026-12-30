"""Blender-only still photographer for registered PBR and HDRI assets."""
from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bvl import assets
from bvl.scenes import parts, studio
from bvl.scenes.media import Media
from bvl.storage import child


def swatch(root, folder, ref):
    info = assets.verify(root, [ref])[ref]
    if info['kind'] not in ('pbr', 'hdri'):
        raise ValueError('只允许 PBR 和 HDRI')
    target = child(folder, ref+'.png')
    if target.exists():
        raise FileExistsError(target)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new('Sample lighting')
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 12
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 4
    scene.cycles.sample_clamp_indirect = 4.0
    scene.view_settings.view_transform = 'AgX'
    scene.render.resolution_x, scene.render.resolution_y = 560, 315
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '8'
    scene.render.use_overwrite = False
    scene.render.filepath = str(target)

    slate = parts.material('Graphite', (.042, .052, .065), .16, .43)
    brass = parts.material('Edge', (.62, .36, .128), .88, .24)
    if info['kind'] == 'pbr':
        scene.world.color = (.09, .09, .09)
        studio.studio(scene, slate, 'studio')
        mat = Media(root, {'ground': ref}).surface(ref)
        parts.disc('Plinth', .99, .17, (0,0,.085), slate, bevel=.038)
        parts.ring('Detail', .98, .011, .085, brass)
        orb = parts.sphere('Surface', 1.06, (0,0,1.23), mat)
        # The equator is twice as long as the pole-to-pole meridian.
        for loop in orb.data.uv_layers.active.data:
            loop.uv.x *= 2
    else:
        env = {'hdri': ref, 'strength': .85}
        Media(root, {'environment': env}).world(scene, env)
        chrome = parts.material('Mirror', (.82,.85,.88), 1, .045)
        gray = parts.material('Neutral', (.34,.34,.34), 0, .78)
        parts.disc('Plinth', 2.22, .18, (0,0,.09), slate, bevel=.045)
        parts.ring('Detail', 2.21, .012, .08, brass)
        parts.sphere('Reflection', .9, (-1,0,1.08), chrome)
        parts.sphere('Diffuse', .9, (1,0,1.08), gray)
    bpy.ops.object.camera_add(location=(0,-7.5,2.42))
    scene.camera = camera = bpy.context.object
    camera.data.lens = 56
    studio.look(camera, (0,0,1.14 if info['kind']=='pbr' else .98))
    if 'FINISHED' not in bpy.ops.render.render(write_still=True):
        raise RuntimeError(f'未完成静态缩略图 {ref}')


if __name__ == '__main__':
    base, temp, *refs = sys.argv[sys.argv.index('--')+1:]
    root, folder = Path(base), Path(temp)
    if (folder.parent != child(root, 'assets', 'catalog')
            or not folder.name.startswith('.swatch-') or not folder.is_dir()):
        raise ValueError('缩略图仅写入本地资产库临时目录')
    for ref in refs:
        swatch(root, folder, ref)
