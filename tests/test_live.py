"""No native Blender process is started by these protocol and edit tests."""
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from bvl import live, live_bridge


def request(method, ident=1, **params):
    obj = dict(jsonrpc='2.0', method=method, params=params)
    if ident is not None:
        obj['id'] = ident
    return (json.dumps(obj) + '\n').encode()


def invoke(name, **args):
    return request('tools/call', 42, name=name, arguments=args)


HELLO = request('initialize', 0, protocolVersion='2025-06-18', capabilities={},
                clientInfo=dict(name='test',version='1'))
READY = request('notifications/initialized', None)


class Protocol(unittest.TestCase):
    def exchange(self, data, edit=False, side_effect=None):
        self.call = Mock(return_value={'frame':1}, side_effect=side_effect)
        out = BytesIO()
        live.serve(BytesIO(data), out, self.call, edit)
        return [json.loads(row) for row in out.getvalue().splitlines()]

    def test_lifecycle_and_preview(self):
        replies = self.exchange(request('tools/list') + HELLO + invoke('scene_info') + READY
                                + request('tools/list') + invoke('camera_preview') + request('ping'),
                                side_effect=[{'png':'abc'}])
        self.assertEqual(6,len(replies))
        self.assertIn('error',replies[0])
        self.assertEqual('2025-06-18',replies[1]['result']['protocolVersion'])
        self.assertIn('error',replies[2])
        self.assertEqual({'scene_info','camera_preview'},{t['name'] for t in replies[3]['result']['tools']})
        self.assertEqual({'type':'image','mimeType':'image/png','data':'abc'},
                         replies[4]['result']['content'][0])
        self.assertEqual({},replies[5]['result'])
        self.call.assert_called_once_with('camera_preview',{})

    def test_read_only_never_forwards_mutations_or_input_paths(self):
        data = HELLO + READY + invoke('set_camera',factor=1) + invoke('run_python',code='pass')
        data += invoke('camera_preview',path='x') + request('tools/call',None,name='scene_info')
        replies = self.exchange(data)
        self.call.assert_not_called()
        self.assertEqual(4,len(replies))
        self.assertTrue(all('error' in r for r in replies[1:]))

    def test_stdin_framing_and_method_errors(self):
        bad = b'{\n'+b'x'*70000+b'\n'+b'{"method":"ping","method":"ping"}\n'
        replies=self.exchange(bad + HELLO + READY + request('unknown') + invoke('scene_info'),
                              side_effect=ValueError('no camera'))
        self.assertEqual(6,len(replies))
        self.assertTrue(all('error' in r for r in replies[:3]))
        self.assertEqual(-32601,replies[4]['error']['code'])
        self.assertTrue(replies[-1]['result']['isError'])

    def test_values_not_coerced_or_cumulative(self):
        data = HELLO + READY
        for value in [True,-1,0,3,None,'1',float('inf')]:
            data += invoke('set_camera',factor=value)
        data += invoke('set_light',light='Sun',factor=9) + invoke('set_camera',factor=1.2)
        results=self.exchange(data,edit=True)
        self.call.assert_called_once_with('set_camera',{'factor':1.2})
        self.assertFalse(results[-1]['result']['isError'])

    def test_no_process_before_an_explicit_call(self):
        with patch.object(live.subprocess,'Popen') as popen:
            with live.session(Path('elsewhere.blend')) as call:
                self.assertTrue(callable(call))
            popen.assert_not_called()


class Adjustments(unittest.TestCase):
    def setUp(self):
        def data(**kw):
            return NS(users=1,animation_data=None,**kw)
        self.cam=NS(data=data(type='PERSP',lens=50),type='CAMERA',name='Camera')
        self.lamp=NS(data=data(energy=100),type='LIGHT',name='Key')
        self.editor=live_bridge.Adjustments(NS(camera=self.cam,objects={'Key':self.lamp}),True)

    def test_absolute_from_original_undo_and_restore(self):
        self.editor.apply('set_camera',{'factor':1.1})
        self.editor.apply('set_camera',{'factor':1.2})
        self.assertAlmostEqual(60,self.cam.data.lens)
        self.editor.apply('undo',{})
        self.assertAlmostEqual(55,self.cam.data.lens)
        self.editor.apply('set_light',{'light':'Key','factor':.4})
        self.assertEqual(40,self.lamp.data.energy)
        self.editor.apply('restore',{})
        self.assertEqual((50,100),(self.cam.data.lens,self.lamp.data.energy))
        self.assertEqual(0,len(self.editor.history))

    def test_animated_data_shared_lights_read_only_and_bad_inputs(self):
        for users,anim in [(2,None),(1,object())]:
            self.lamp.data.users,self.lamp.data.animation_data=users,anim
            self.assertRaises(ValueError,self.editor.apply,'set_light',{'light':'Key','factor':2})
        self.assertRaises(ValueError,self.editor.apply,'set_camera',{'factor':99})
        self.editor.edit=False
        self.assertRaises(ValueError,self.editor.apply,'set_camera',{'factor':1.1})
        self.assertFalse(self.editor.history)


class SmokeSelection(unittest.TestCase):
    def setUp(self):
        self.cam = NS(name='Studio', type='CAMERA', data=NS(type='ORTHO', users=1,
                      animation_data=None, lens=35))
        self.key = NS(name='Key', type='LIGHT', data=NS(users=1, animation_data=None, energy=100))

    def check(self, lights):
        from contextlib import nullcontext

        class Objects(list):
            def get(self, name):
                return next((o for o in self if o.name == name), None)
        scene = NS(frame_current=1, camera=self.cam, objects=Objects([self.cam]+lights))
        editor = live_bridge.Adjustments(scene,True)

        def call(name, args):
            if name == 'camera_preview':
                return {'png':'aGVsbG8='}
            if name != 'scene_info':
                editor.apply(name, args)
            return live_bridge._info(scene,editor)

        args = NS(blend=Path('fake.blend'), frame=1, smoke=True, edit=True)
        with patch.object(live,'session',return_value=nullcontext(call)),patch.object(live,'digest',return_value='abc'):
            result = live.command(None, args)
        self.assertEqual(0,len(editor.history))
        self.assertEqual(100,self.key.data.energy)
        self.assertEqual(35,self.cam.data.lens)
        return result

    def test_ortho_skips_camera_and_uses_an_editable_lamp(self):
        shared = NS(name='Shared', type='LIGHT', data=NS(users=2, animation_data=None, energy=20))
        zero = NS(name='Off', type='LIGHT', data=NS(users=1, animation_data=None, energy=0))
        r = self.check([shared, zero, self.key])
        self.assertTrue(r['undo'] and r['restore'])
        self.assertIn('透视',r['skipped_camera'])
        self.assertEqual('Key',r['tested_light'])
        self.assertNotIn('tested_camera',r)

    def test_animated_camera_and_all_lights_unavailable(self):
        self.cam.data.type='PERSP'
        self.cam.animation_data=object()
        self.key.data.animation_data=object()
        r=self.check([self.key])
        self.assertIn('动画',r['skipped_camera'])
        self.assertTrue(r['skipped_light'])
        self.assertFalse(r['undo'] or r['restore'])
        self.assertTrue(r['preview_base64_length'])
        editor=live_bridge.Adjustments(NS(camera=self.cam),True)
        self.assertRaises(ValueError,editor.apply,'set_camera',{'factor':1.1})
        self.cam.animation_data=None
        self.cam.data.type='ORTHO'
        self.assertRaises(ValueError,editor.apply,'set_camera',{'factor':1.1})

    def test_lens_available(self):
        self.cam.data.type='PERSP'
        r=self.check([self.key])
        self.assertEqual('Studio',r['tested_camera'])
        self.assertTrue(r['undo'] and r['restore'])
        self.assertNotIn('tested_light',r)
