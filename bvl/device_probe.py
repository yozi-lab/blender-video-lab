"""Runs in a disposable Blender process. Never export device IDs or preferences."""
import json
from pathlib import Path
import sys

import bpy

prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.refresh_devices()
devices = [{'name': d.name, 'type': d.type} for d in prefs.devices]
Path(sys.argv[-1]).write_text(json.dumps({'devices': devices}), encoding='utf-8')
