"""Blender worker for a checked, meter-scale static scene. Writes a new file."""
from pathlib import Path
import sys

import bpy
from mathutils import Quaternion, Vector
from math import radians

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bvl.storage import read_json, write_json
from bvl.scenes.audit import delivery_errors


def camera_probe(camera):
    # Stay 2 cm behind the lens so the neutral rig ray does not hit this proxy.
    bpy.ops.mesh.primitive_cube_add(size=.02)
    probe = bpy.context.object
    probe.name = 'BVL flight probe'
    probe.parent = camera
    probe.location = (0,0,.02)
    for channel in ('camera','diffuse','glossy','transmission','volume_scatter','shadow'):
        setattr(probe,'visible_'+channel,False)
    return probe


def build(folder):
    p = read_json(folder/'plan.json')
    rows = read_json(folder/'track.json')['rows']
    s = bpy.context.scene
    issues = delivery_errors(bpy,s)
    if issues or s.unit_settings.scale_length != 1 or not s.frame_start <= p['start'] <= s.frame_end:
        raise ValueError(str(issues) or '要求米制静态场景与有效机位帧')
    if any(getattr(block,'animation_data',None) for block in bpy.data.user_map()):
        raise ValueError('双版本对照要求静态底稿，不可含动画数据')
    s.frame_set(p['start'])
    src = s.camera
    if (not src or src.data.type != 'PERSP' or src.data.shift_x or src.data.shift_y
            or src.data.clip_start < .02 or src.data.dof.use_dof):
        raise ValueError('要求光轴居中、未开景深的透视相机，近裁面至少 2cm')
    initial = src.matrix_world.to_quaternion()
    start = src.matrix_world.translation.copy()
    for marker in list(s.timeline_markers):
        s.timeline_markers.remove(marker)
    cam = bpy.data.objects.new('BVL flight',src.data.copy())
    s.collection.objects.link(cam)
    s.camera = cam
    cam.rotation_mode = 'QUATERNION'
    n = len(rows)
    s.frame_start, s.frame_end = 1, 2*n
    render = s.render
    render.resolution_x, render.resolution_y = p['width'], p['width']*9//16
    render.pixel_aspect_x = render.pixel_aspect_y = 1
    render.fps, render.fps_base = p['fps'], 1
    render.use_motion_blur = False
    render.filepath = '//draft/'
    s.cycles.samples = p['samples']
    s.cycles.use_animated_seed = False
    s.cycles.use_denoising = True
    points = [start+Vector(r['offset']) for r in rows]
    graph = bpy.context.evaluated_depsgraph_get()
    for a,b in zip(points,points[1:]):
        if s.ray_cast(graph,a,(b-a).normalized(),distance=(b-a).length)[0]:
            raise ValueError('相机相邻帧间的中心线撞到场景，需调整航线')
    prev = initial
    for take in range(2):
        s.timeline_markers.new(('A | neutral','B | banking')[take],frame=take*n+1)
        for i,pos in enumerate(points):
            # A short look-ahead. Blend the original gaze into the flight heading.
            ahead = points[min(n-1,i+4)]-points[max(0,i-1)]
            ahead.z = .45*ahead.z - .155*Vector(ahead.xy).length
            t = min(1, i/(.32*(n-1)))
            q = initial.slerp(ahead.to_track_quat('-Z','Y'), t*t*(3-2*t))
            if take:
                q = q @ Quaternion((0,0,1),radians(rows[i]['bank']))
            if q.dot(prev)<0:
                q.negate()
            cam.location, cam.rotation_quaternion = pos, q
            for field in ('location','rotation_quaternion'):
                cam.keyframe_insert(data_path=field,frame=take*n+i+1)
            prev = q
    # Linear positions keep subframes on the verified segments, one hard cut in between.
    action = cam.animation_data.action
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for key in curve.keyframe_points:
                        key.interpolation = 'CONSTANT' if key.co.x == n else 'LINEAR'
    probe = camera_probe(cam)
    s.frame_set(1)
    if delivery_errors(bpy,s):
        raise ValueError('新场景重开条件不满足')
    write_json(folder/'travel.json',dict(origin=list(start),camera=cam.name,probe=probe.name,
        lens=cam.data.lens, end=list(points[-1]), segments_checked=n-1))
    if 'FINISHED' not in bpy.ops.wm.save_as_mainfile(filepath=str(folder/'scene.blend'),compress=True):
        raise RuntimeError('另存失败')


if __name__ == '__main__':
    build(Path(sys.argv[-1]))
