"""Fail loudly if Blender ignored an add-on or failed to register the panel."""
import sys

import addon_utils
import bpy

expected = sys.argv[-1].split(',')
for name in expected:
    if name not in ('bvl_shot_desk','node_wrangler','rigify'):
        raise ValueError('Unexpected add-on')
    # Some built-ins require an in-memory preference slot during registration.
    # Never save preferences. The entire Blender user directory is disposable.
    module = addon_utils.enable(name, default_set=True, persistent=True)
    if not module or name not in bpy.context.preferences.addons:
        raise RuntimeError('Add-on not enabled: ' + name)
if bpy.app.background and 'bvl_shot_desk' in expected:
    if not hasattr(bpy.types, 'BVL_PT_shot_desk'):
        raise RuntimeError('Shot Desk panel missing')
    s = bpy.context.scene
    s.frame_start, s.frame_end = 10, 17
    for where, frame in [('START', 10), ('MID', 13), ('END', 17)]:
        result = bpy.ops.bvl.review_frame(where=where)
        if 'FINISHED' not in result or s.frame_current != frame:
            raise RuntimeError('Review frame check failed: ' + where)
print('BVL_ADDONS_OK')
