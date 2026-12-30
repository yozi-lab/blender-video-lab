"""Opt-in exercise of a real Blender copy and the actual MCP stdio process."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bvl import tools
from bvl.storage import digest


class NativeSession(unittest.TestCase):
    def test_camera_preview_and_undo(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'test.blend'
            setup = """
import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
s=bpy.context.scene
bpy.ops.mesh.primitive_cube_add()
bpy.ops.object.camera_add(location=(0,0,8))
s.camera=bpy.context.object
bpy.ops.object.light_add(type='POINT',location=(0,1,4))
bpy.context.object.name='Light'
bpy.context.object.data.energy=100
s.render.resolution_x=160
s.render.resolution_y=96
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])
"""
            subprocess.run([tools.blender(),'-b','--factory-startup','--disable-autoexec','--python-exit-code','1',
                            '--python-expr',setup,'--',str(src)], check=True,stdout=subprocess.DEVNULL)
            before=digest(src)
            commands=[dict(id=0,method='initialize',params=dict(protocolVersion='2025-11-25',
                      capabilities={},clientInfo={'name':'integration','version':'1'})),
                      dict(method='notifications/initialized'),dict(id=1,method='tools/list')]
            for i,(name,args) in enumerate([
                    ('scene_info',{}),('set_camera',dict(factor=1.15)),('camera_preview',{}),('undo',{}),
                    ('set_light',dict(light='Light',factor=.5)),('restore',{}),('scene_info',{})],2):
                commands.append(dict(method='tools/call',id=i,params=dict(name=name,arguments=args)))
            stream=''.join(json.dumps(dict(row,jsonrpc='2.0'))+'\n' for row in commands)
            p=subprocess.run([sys.executable,'-m','bvl.live','--blend',str(src),'--frame','1','--edit'],
                             input=stream,text=True,capture_output=True,timeout=160)
            self.assertEqual(0,p.returncode,p.stderr[-1000:])
            messages=[json.loads(line) for line in p.stdout.splitlines()]
            self.assertEqual(list(range(9)),[r['id'] for r in messages])
            for msg in messages:
                self.assertNotIn('error',msg)
                self.assertFalse(msg['result'].get('isError',False),str(msg)[:320])
            def record(n):
                return json.loads(messages[n]['result']['content'][0]['text'])
            self.assertAlmostEqual(record(2)['lens']*1.15,record(3)['lens'],places=4)
            image=messages[4]['result']['content'][0]
            self.assertEqual(image['type'],'image')
            self.assertTrue(base64.b64decode(image['data']).startswith(b'\x89PNG'))
            self.assertEqual(record(2)['lens'],record(5)['lens'])
            self.assertAlmostEqual(record(2)['lights']['Light']*.5,record(6)['lights']['Light'])
            self.assertEqual(record(2),record(8))
            self.assertEqual(before,digest(src))
