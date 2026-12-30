"""Blender-only batch preview. All source and output paths supplied by the controller."""
import os
from pathlib import Path
import sys

import bpy

s = bpy.context.scene
dest = Path(sys.argv[-1])
if bpy.app.autoexec_fail or s.render.engine != 'CYCLES' or any(dest.iterdir()):
    raise ValueError('需要可信的 Cycles 工程和空帧目录')
r = s.render
r.use_compositing = r.use_sequencer = r.use_multiview = False
r.use_border = r.use_stamp = r.use_overwrite = False
r.use_file_extension = r.use_persistent_data = True
r.filepath = str(dest/'frame_####')
r.image_settings.file_format = 'PNG'
r.image_settings.color_mode = 'RGB'
r.image_settings.color_depth = '8'
s.cycles.device = 'CPU'
backend = os.environ.get('BVL_LOOK_DEVICE', 'CPU').upper()
if backend != 'CPU':
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = backend
    prefs.refresh_devices()
    for device in prefs.devices:
        device.use = device.type == backend
    if not any(device.use for device in prefs.devices):
        raise RuntimeError(f'没有可用的 {backend} 设备')
    s.cycles.device = 'GPU'
if 'FINISHED' not in bpy.ops.render.render(animation=True):
    raise RuntimeError('试镜中断')
