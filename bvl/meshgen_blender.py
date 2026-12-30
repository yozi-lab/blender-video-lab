"""Blender-only importer operating on the private working directory."""
import json
import math
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bvl.scenes.audit import delivery_errors


def inspect():
    scene = bpy.context.scene
    errors = delivery_errors(bpy, scene)
    if errors:
        raise ValueError('、'.join(errors))
    meshes = [obj for obj in scene.objects if obj.type == 'MESH']
    if not meshes or any(not obj.data.polygons for obj in meshes):
        raise ValueError('未找到有效网格面')
    for obj in meshes:
        if not all(math.isfinite(v) for row in obj.matrix_world for v in row):
            raise ValueError('网格变换无效')
        if not all(math.isfinite(v) for point in obj.data.vertices for v in point.co):
            raise ValueError('网格坐标无效')
        if not any(p.area > 0 for p in obj.data.polygons):
            raise ValueError('网格全部退化')
    return dict(meshes=len(meshes), vertices=sum(len(o.data.vertices) for o in meshes),
                polygons=sum(len(o.data.polygons) for o in meshes), materials=len(bpy.data.materials),
                packed_images=sum(bool(i.packed_files) for i in bpy.data.images),
                blender=bpy.app.version_string)


def main(action):
    root = Path.cwd()
    target = root/'model.blend'
    if action == 'import':
        bpy.ops.wm.read_factory_settings(use_empty=True)
        if 'FINISHED' not in bpy.ops.import_scene.gltf(filepath=str(root/'input.glb'),
                                                       import_pack_images=True):
            raise RuntimeError('GLB 导入失败')
        bpy.ops.file.pack_all()
        bpy.data.orphans_purge(do_recursive=True)
        bpy.context.view_layer.update()
        before = inspect()
        (root/'inspection.json').write_text(json.dumps(before), encoding='utf8')
        if target.exists() or 'FINISHED' not in bpy.ops.wm.save_as_mainfile(filepath=str(target)):
            raise RuntimeError('无法保存独立工程')
    elif action == 'check':
        bpy.ops.wm.open_mainfile(filepath=str(target), load_ui=False, use_scripts=False)
        if inspect() != json.loads((root/'inspection.json').read_text(encoding='utf8')):
            raise ValueError('重开后网格或材质计数不一致')
    else:
        raise ValueError('未知导入操作')


if __name__ == '__main__':
    main(sys.argv[-1])
