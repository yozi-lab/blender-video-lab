"""Blender-only proof passes. Never save the modified scene or use its output paths."""
from pathlib import Path
import os
import sys

def volume_only(slots):
    """A clay surface must not turn a volume domain into an opaque box."""
    if not slots:
        return False
    for slot in slots:
        tree = getattr(slot.material, 'node_tree', None)
        if not tree:
            return False
        outputs = [n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output]
        if not outputs or any(n.inputs['Surface'].is_linked or not n.inputs['Volume'].is_linked
                              for n in outputs):
            return False
    return True


def hide_for_trial(obj):
    # Evaluating the next frame would restore an animated hide_render value.
    # Only touch the unsaved trial database, never the packed scene or its mesh.
    if obj.animation_data:
        obj.animation_data_clear()
    obj.hide_render = True


def neutral_rig(scene, clay):
    import bpy
    if clay:
        # Local trial copy only. Bypass no mesh with a visible surface.
        for o in scene.objects:
            if o.type in ('MESH','VOLUME') and volume_only(o.material_slots):
                hide_for_trial(o)
    for obj in scene.objects:
        if obj.type == 'LIGHT':
            hide_for_trial(obj)
    scene.world = bpy.data.worlds.new('Neutral field')
    scene.world.color = (.18,) * 3
    if clay:
        mat = bpy.data.materials.new('Clay')
        mat.use_nodes = True
        shader = mat.node_tree.nodes['Principled BSDF']
        shader.inputs['Base Color'].default_value = (.46, .46, .46, 1)
        shader.inputs['Roughness'].default_value = .64
        scene.view_layers[0].material_override = mat
    rig = []
    for name in ('Softbox', 'Strip'):
        obj = bpy.data.objects.new(name, bpy.data.lights.new(name, 'AREA'))
        scene.collection.objects.link(obj)
        obj.data.shape = 'RECTANGLE'
        rig.append(obj)
    return rig


def place(scene, rig):
    import bpy
    from mathutils import Vector
    # Use the apparent frame width at the focal plane, not a fixed number of metres.
    cam = scene.camera
    pose = cam.matrix_world.normalized()
    lens = cam.data
    if lens.dof.use_dof:
        distance = lens.dof.focus_distance
        if lens.dof.focus_object:
            distance = -(pose.inverted() @ lens.dof.focus_object.matrix_world.translation).z
    else:
        graph = bpy.context.evaluated_depsgraph_get()
        hit, pt, *_ = scene.ray_cast(graph, pose.translation, -pose.col[2].xyz)
        distance = -(pose.inverted() @ pt).z if hit else lens.dof.focus_distance
    distance = max(lens.clip_start, distance)
    frame = lens.view_frame(scene=scene)
    span = max((v - frame[0]).length for v in frame)
    if lens.type == 'PERSP':
        span *= distance / abs(frame[0].z)
    target = pose @ Vector((0, 0, -distance))
    for obj, offset, width, height, energy in [
            (rig[0], (-.45, .50, .40), .42, .52, 13),
            (rig[1], (.55, .24, -.14), .08, .45, 8)]:
        obj.location = target + pose.to_3x3() @ Vector(offset) * span
        obj.rotation_euler = (target - obj.location).to_track_quat('-Z', 'Y').to_euler()
        obj.data.size, obj.data.size_y = width * span, height * span
        obj.data.energy = energy * span ** 2


def main():
    import bpy
    stage, destination, frames = sys.argv[sys.argv.index('--') + 1:]
    root = Path(destination).resolve(strict=True)
    scene = bpy.context.scene
    if stage not in ('model', 'surface', 'light') or not root.is_dir():
        raise ValueError('未知试帧阶段或目录无效')
    if not scene.camera or len(scene.view_layers) != 1 or bpy.app.autoexec_fail:
        raise ValueError('需要单图层、无需自动脚本的相机工程')
    numbers = list(map(int, frames.split(',')))
    if len(set(numbers)) != len(numbers) or not all(
            scene.frame_start <= n <= scene.frame_end and 1 <= n <= 9999 for n in numbers):
        raise ValueError('重复或越界帧号')
    paths = {n: root / f'frame_{n:04d}.png' for n in numbers}
    for path in paths.values():
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    r = scene.render
    r.engine = 'CYCLES'
    r.use_compositing = r.use_sequencer = r.use_multiview = False
    r.use_border = r.use_stamp = False
    r.image_settings.file_format = 'PNG'
    r.image_settings.color_mode = 'RGB'
    r.image_settings.color_depth = '8'
    scene.cycles.device = 'CPU'
    backend = os.environ.get('BVL_LOOK_DEVICE', 'CPU').upper()
    if backend != 'CPU':
        prefs = bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type = backend
        prefs.refresh_devices()
        for device in prefs.devices:
            device.use = device.type == backend
        if not any(device.use for device in prefs.devices):
            raise RuntimeError(f'没有可用的 {backend} 设备')
        scene.cycles.device = 'GPU'
        r.use_persistent_data = True
    scene.cycles.samples = min(scene.cycles.samples, 16)
    rig = neutral_rig(scene, stage == 'model') if stage != 'light' else None
    if rig:
        r.use_motion_blur = False
    for n, path in paths.items():
        scene.frame_set(n)
        if rig:
            scene.view_settings.exposure = 0
            place(scene, rig)
            # Keep the original focus distance for light placement, then inspect sharp edges.
            dof = scene.camera.data.dof
            was_enabled = dof.use_dof
            dof.use_dof = False
        if 'FINISHED' not in bpy.ops.render.render(write_still=False):
            raise RuntimeError(f'试渲 F{n} 未完成')
        if rig:
            dof.use_dof = was_enabled
        # Reserve exclusively even if another process created the file during render.
        path.touch(exist_ok=False)
        bpy.data.images['Render Result'].save_render(str(path), scene=scene)


if __name__ == '__main__':
    main()
