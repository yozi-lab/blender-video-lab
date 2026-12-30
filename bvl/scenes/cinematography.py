"""Bake a validated camera to ordinary Blender 5.2 actions, without live drivers."""
import math

import bpy
from mathutils import Matrix, Quaternion, Vector

from . import lens


def _orientations(poses, roll_deg, orbit):
    twist = Quaternion((0, 0, 1), math.radians(roll_deg))
    previous = None
    axes = lens.right_axes(poses, orbit=orbit)
    for i, (pose, axis) in enumerate(zip(poses, axes), 1):
        forward = Vector(pose.aim) - Vector(pose.position)
        if forward.length == 0:
            raise ValueError(f'cinema F{i} 坐标精度不足，请减小场景偏移')
        forward.normalize()
        right = Vector(axis)
        right -= forward * right.dot(forward)
        right.normalize()
        up = right.cross(forward)
        rotation = Matrix((right, up, -forward)).transposed().to_quaternion() @ twist
        if previous is not None and previous.dot(rotation) < 0:
            rotation.negate()
        previous = rotation
        yield tuple(rotation)


def _animate(owner, channels):
    """Only add curves for varying channels; use bulk writes for long shots."""
    bag = None
    for path, rows in channels.items():
        for index, values in enumerate(zip(*rows)):
            if min(values) == max(values):
                continue
            if bag is None:
                action = bpy.data.actions.new('Cinematic · ' + owner.name)
                slot = action.slots.new(id_type=owner.id_type, name=owner.name)
                strip = action.layers.new('Shot').strips.new(type='KEYFRAME')
                bag = strip.channelbags.new(slot)
                ad = owner.animation_data_create()
                ad.action = action
                ad.action_slot = slot
            curve = bag.fcurves.new(data_path=path, index=index)
            curve.keyframe_points.add(len(values))
            curve.keyframe_points.foreach_set('co', [v for pair in enumerate(values, 1) for v in pair])
            for key in curve.keyframe_points:
                key.interpolation = 'LINEAR'
            curve.update()


def apply(scene, shot, targets):
    """Resolve named anchors in the active scene, sample their evaluated world space."""
    config, frames = shot['cinema'], shot['frames']
    lens.validate(config, frames)
    if 'exposure_ev' in config:
        scene.view_settings.exposure = config['exposure_ev']
    if 'shutter_deg' in config:
        angle = config['shutter_deg']
        scene.render.use_motion_blur = angle > 0
        if angle > 0:
            scene.render.motion_blur_shutter = angle/360
    keys = lens.anchors(config)
    for name in sorted(keys):
        if targets.get(name) is None:
            raise ValueError(f'cinema 缺少场景锚点 {name}')

    def locations(frame):
        scene.frame_set(frame)
        graph = bpy.context.evaluated_depsgraph_get()
        return {name: tuple(targets[name].evaluated_get(graph).matrix_world.translation)
                for name in keys}

    initial = scene.frame_current, scene.frame_subframe
    try:
        poses = list(lens.trajectory(config, frames, locations if keys else None))
        rotations = list(_orientations(poses, config.get('roll_deg', 0), 'orbit_deg' in config))
        data = bpy.data.cameras.new('Cinematic')
        camera = bpy.data.objects.new('Cinematic', data)
        scene.collection.objects.link(camera)
        camera.rotation_mode = 'QUATERNION'
        camera.location = poses[0].position
        camera.rotation_quaternion = rotations[0]
        data.sensor_fit = 'HORIZONTAL'
        data.sensor_width = config.get('sensor_mm', 36)
        data.clip_start = config.get('clip_start', lens.NEAR)
        data.clip_end = config.get('clip_end', lens.FAR)
        data.lens = poses[0].lens_mm
        data.shift_x = config.get('shift_x', 0)
        data.shift_y = config.get('shift_y', 0)
        data.dof.use_dof = poses[0].focus_distance is not None
        optical = {'lens': [(p.lens_mm,) for p in poses]}
        if data.dof.use_dof:
            data.dof.aperture_fstop = config.get('f_stop', 2.8)
            data.dof.aperture_blades = config.get('blades', 0)
            data.dof.focus_distance = poses[0].focus_distance
            optical['dof.focus_distance'] = [(p.focus_distance,) for p in poses]
        _animate(camera, {'location': [p.position for p in poses], 'rotation_quaternion': rotations})
        _animate(data, optical)
        scene.camera = camera
        return camera
    finally:
        scene.frame_set(initial[0], subframe=initial[1])
