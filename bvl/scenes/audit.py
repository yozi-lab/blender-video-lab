"""Open a self-contained BVL scene in a clean Blender process. No save or render."""
import json
import math
from pathlib import Path
import sys

SIDES = ('left', 'bottom', 'right', 'top')
DEFAULT_SAFE = (.05, .05, .95, .95)


def settings_errors(scene, spec):
    r, errors = scene.render, []
    output = r.image_settings
    if (scene.frame_start, scene.frame_end, scene.frame_step) != (1, spec['frames'], 1):
        errors.append('帧范围或步长不符')
    if not math.isclose(r.fps / r.fps_base, spec['fps'], abs_tol=1e-6):
        errors.append('帧率不符')
    if ((r.resolution_x, r.resolution_y, r.resolution_percentage) !=
            (spec['width'], spec['height'], 100) or r.use_border or r.pixel_aspect_x != r.pixel_aspect_y):
        errors.append('输出画幅、裁剪或像素比例不符')
    if (output.file_format, output.color_mode, output.color_depth) != ('PNG', 'RGB', '8'):
        errors.append('执行器要求 8 位 RGB PNG')
    if r.engine != 'CYCLES' or scene.cycles.samples != spec['samples']:
        errors.append('渲染引擎或采样不符')
    return errors


def unsafe_cache(cache):
    return (not cache.is_baked or cache.use_disk_cache or getattr(cache, 'use_external', False))


def delivery_errors(bpy, scene):
    data, issues = bpy.data, []
    if data.libraries:
        issues.append('仍有链接库')
    if any(bpy.utils.blend_paths(packed=False)):
        issues.append('仍有未打包的外部文件路径')
    for image in data.images:
        if image.source in {'FILE', 'TILED', 'SEQUENCE', 'MOVIE'} and not image.packed_files:
            issues.append('未打包图像 ' + image.name)
    if data.texts:
        issues.append('不允许附带文本块或脚本')
    if len(data.scenes) != 1:
        issues.append('每个镜头应只保存一个场景')
    if bpy.app.autoexec_fail:
        issues.append('检测到被阻止的脚本')
    for block in data.user_map():
        for owner in (block, getattr(block, 'node_tree', None)):
            animation = getattr(owner, 'animation_data', None)
            if animation and animation.drivers:
                issues.append('存在驱动 ' + owner.name)
    world = scene.rigidbody_world
    if world and unsafe_cache(world.point_cache):
        issues.append('刚体模拟未烘焙或依赖磁盘缓存')
    for obj in scene.objects:
        for mod in obj.modifiers:
            cache = getattr(mod, 'point_cache', None)
            if (cache is not None and unsafe_cache(cache)) or mod.type in {'FLUID', 'MESH_SEQUENCE_CACHE'}:
                issues.append('模拟或外部缓存不可独立重放 ' + obj.name)
        for ps in obj.particle_systems:
            if unsafe_cache(ps.point_cache):
                issues.append('粒子缓存未内置 ' + obj.name)
    for group in data.node_groups:
        if any(node.bl_idname in {'GeometryNodeSimulationOutput', 'GeometryNodeBake'} for node in group.nodes):
            issues.append('无法验证几何节点模拟或烘焙 ' + group.name)
    return list(dict.fromkeys(issues))


def violations(bounds, safe, near, far):
    return [name for name, x, limit, sign in zip(
        (*SIDES, 'near', 'far'), bounds, (*safe, near, far), (-1, -1, 1, 1, -1, 1))
            if sign * (x - limit) > 1e-6]


class Framing:
    def __init__(self, safe):
        self.safe = safe
        self.tightest = {}
        self.vertex_rechecks = 0
        self.failed_frames = set()
        self.failures = []

    def fail(self, frame, obj, issues):
        self.failed_frames.add(frame)
        if len(self.failures) < 20:
            self.failures.append(dict(frame=frame, object=obj, issues=issues))

    def record(self, frame, name, box, near, far, vertices):
        # For points in front of the camera, the projected box encloses the
        # mesh. Skip vertices only if neither failure nor a new extreme is possible.
        def tighter(side, value):
            previous = self.tightest.get(side)
            if previous is None:
                return True
            return value < previous['value'] if side in SIDES[:2] else value > previous['value']

        if not violations(box, self.safe, near, far) and not any(
                tighter(side, value) for side, value in zip(SIDES, box)):
            return
        self.vertex_rechecks += 1
        bounds = vertices()
        problems = violations(bounds, self.safe, near, far)
        if problems:
            self.fail(frame, name, problems)
        if bounds[4] <= 0:
            return
        for side, value in zip(SIDES, bounds):
            if tighter(side, value):
                self.tightest[side] = dict(frame=frame, object=name, value=value)


def _bounds(points, view, projection):
    # NumPy ships with Blender. The controller never imports it.
    import numpy as np
    eye = points @ view[:3, :3].T + view[:3, 3]
    depth = -eye[:, 2]
    if not np.isfinite(eye).all():
        raise ValueError('主体网格存在非有限坐标')
    near, far = float(depth.min()), float(depth.max())
    if near <= 0:
        return 0, 0, 0, 0, near, far
    clip = eye @ projection[:, :3].T + projection[:, 3]
    xy = (clip[:, :2] / clip[:, 3:]) * .5 + .5
    return (*map(float, xy.min(axis=0)), *map(float, xy.max(axis=0)), near, far)


def _subject(scene, key):
    obj = scene.objects.get('__BVL__' + key) or scene.objects.get(key)
    if obj is None:
        raise ValueError('未找到构图主体 ' + key)
    meshes = [m for m in (obj, *obj.children_recursive) if m.type == 'MESH']
    if not meshes:
        raise ValueError('构图主体没有网格 ' + key)
    return meshes


def _measure(scene, dg, cam, groups, framing, frame):
    import numpy as np
    r, d = scene.render, cam.data
    projection = np.asarray(cam.calc_matrix_camera(dg, x=r.resolution_x, y=r.resolution_y,
                                                   scale_x=r.pixel_aspect_x, scale_y=r.pixel_aspect_y))
    view = cam.matrix_world.normalized().inverted()
    for key, meshes in groups.items():
        found = False
        for obj in meshes:
            mesh = obj.evaluated_get(dg)
            count = len(mesh.data.vertices)
            if mesh.hide_render or not mesh.visible_camera or not count:
                continue
            found = True
            transform = np.asarray(view @ mesh.matrix_world)
            box = _bounds(np.asarray(mesh.bound_box), transform, projection)

            def vertices():
                points = np.empty(count * 3, dtype=np.float32)
                mesh.data.vertices.foreach_get('co', points)
                return _bounds(points.reshape(-1, 3), transform, projection)

            framing.record(frame, obj.name, box, d.clip_start, d.clip_end, vertices)
        if not found:
            framing.fail(frame, key, ['no_renderable_mesh'])


def inspect(bpy, spec):
    scene = bpy.context.scene
    errors, warnings = settings_errors(scene, spec) + delivery_errors(bpy, scene), []
    report = dict(blender=bpy.app.version_string, errors=errors, warnings=warnings, passed=False,
                  packed_images=sum(bool(im.packed_files) for im in bpy.data.images))
    if not scene.camera:
        errors.append('缺少活动摄影机')
    if errors:
        return report
    n = spec['frames']
    config = spec.get('framing', {})
    stats = Framing(config.get('safe', DEFAULT_SAFE))
    groups = {key: _subject(scene, key) for key in config.get('subjects', [])}
    sample = sorted({1, (n+1)//2, n})
    frames = range(1, n+1) if groups or 'cinema' in spec else sample
    previous = None
    camera = report['camera'] = dict(frames=len(frames), samples=[], max_turn_deg=0.0,
        exposure_ev=scene.view_settings.exposure,
        shutter_deg=scene.render.motion_blur_shutter*360 if scene.render.use_motion_blur else 0)
    for setting in ('exposure_ev','shutter_deg'):
        if setting in spec.get('cinema', {}) and not math.isclose(
                camera[setting], spec['cinema'][setting], abs_tol=.0001):
            errors.append(f'{setting} 重开后不一致')
    for frame in frames:
        scene.frame_set(frame)
        dg = bpy.context.evaluated_depsgraph_get()
        cam = scene.camera.evaluated_get(dg)
        d = cam.data
        if d.type not in {'PERSP','ORTHO'} or not 0 < d.clip_start < d.clip_end:
            errors.append(f'F{frame} 摄影机类型或裁剪范围不支持')
            return report
        pos = list(cam.matrix_world.translation)
        rotation = cam.matrix_world.to_quaternion()
        if d.lens <= 0 or not all(math.isfinite(v) for v in (*pos, *rotation, d.lens)):
            errors.append(f'F{frame} 摄影机位姿或焦距无效')
            return report
        if previous and frame == previous[0] + 1:
            delta = math.degrees(previous[1].rotation_difference(rotation).angle)
            delta = min(delta, 360 - delta)
            if delta > camera['max_turn_deg']:
                camera.update(max_turn_deg=round(delta, 5), max_turn_frame=frame)
        previous = (frame, rotation)
        focus = None
        if d.dof.use_dof:
            target = d.dof.focus_object
            focus = d.dof.focus_distance
            if target:
                point = target.evaluated_get(dg).matrix_world.translation
                focus = -(cam.matrix_world.normalized().inverted() @ point).z
            if not math.isfinite(focus) or focus <= 0 or d.dof.aperture_fstop <= 0:
                errors.append(f'F{frame} 对焦距离或光圈无效')
                return report
        if frame in sample:
            camera['samples'].append(dict(frame=frame, name=cam.name, position=pos, lens_mm=d.lens,
                                           focus_m=focus, fstop=d.dof.aperture_fstop if focus else None))
        if groups:
            _measure(scene, dg, cam, groups, stats, frame)
    if camera['max_turn_deg'] > 15:
        warnings.append(f"F{camera['max_turn_frame']} 摄影机单帧转角超过 15°，建议回看")
    if groups:
        report['framing'] = dict(subjects=list(groups), safe=stats.safe, frames=n,
                                 failed_frames=sorted(stats.failed_frames), failures=stats.failures,
                                 tightest=stats.tightest, vertex_rechecks=stats.vertex_rechecks)
        if stats.failed_frames:
            errors.append(f'构图检查未通过，共 {len(stats.failed_frames)} 帧')
    report['passed'] = not errors
    return report


def main():
    import bpy
    spec, report = map(Path, sys.argv[sys.argv.index('--')+1:])
    try:
        if not bpy.data.filepath:
            raise ValueError('未打开待检查的工程')
        result = inspect(bpy, json.loads(spec.read_text(encoding='utf-8')))
    except ValueError as exc:
        result = dict(passed=False, errors=[str(exc)], warnings=[])
    with report.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write('\n')


if __name__ == '__main__':
    main()
