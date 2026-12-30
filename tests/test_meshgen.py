"""Offline test fixture exercises the complete client with no listening socket."""
import argparse
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from bvl import meshgen
from bvl.storage import read_json


def image():
    def chunk(t, v):
        return struct.pack('>I', len(v))+t+v+struct.pack('>I', zlib.crc32(t+v))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR', struct.pack('>IIBBBBB',32,32,8,2,0,0,0))+
            chunk(b'IDAT',zlib.compress((b'\x00'+b'\x12\xab\x49'*32)*32))+chunk(b'IEND',b''))


def tetra(**changes):
    raw = struct.pack('<12f12H',0,0,0,1,0,0,0,1,0,0,0,1,0,2,1,0,1,3,0,3,2,1,2,3)
    header = dict(asset={'version':'2.0'},scene=0,scenes=[dict(nodes=[0])],nodes=[dict(mesh=0)],
                  buffers=[dict(byteLength=len(raw))],
                  bufferViews=[dict(buffer=0,byteLength=48),dict(buffer=0,byteOffset=48,byteLength=24)],
                  accessors=[dict(bufferView=0,componentType=5126,count=4,type='VEC3',
                                  min=[0,0,0],max=[1,1,1]),
                             dict(bufferView=1,componentType=5123,count=12,type='SCALAR')],
                  meshes=[dict(primitives=[dict(attributes=dict(POSITION=0),indices=1)])])
    header.update(changes)
    block = json.dumps(header).encode()
    block += b' '*(-len(block)%4)
    return (struct.pack('<4sIII4s',b'glTF',2,28+len(block)+len(raw),len(block),b'JSON')+
            block+struct.pack('<I4s',len(raw),b'BIN\x00')+raw)


class Pipeline(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.root = self.base/'runs'
        self.src = self.base/'sample.png'
        self.src.write_bytes(image())
        self.folder = self.root/'meshgen/prop'
        self.parser = argparse.ArgumentParser()
        meshgen.register(self.parser.add_subparsers(dest='action'))
        self.req_before = meshgen._request
        self.network = patch('bvl.meshgen._request')
        self.req = self.network.start()
        self.addCleanup(self.network.stop)

    def call(self, *args):
        return meshgen.command(self.root,self.parser.parse_args(['meshgen','prop',*map(str,args)]))

    def prepare(self):
        r = self.call('--reference',self.src)
        self.assertEqual(r['state'],'planned')
        self.assertEqual(self.call()['state'],'planned')
        self.req.assert_not_called()
        self.graph = read_json(self.folder/'workflow.json')
        self.assertEqual(self.graph['9']['class_type'],'SaveGLB')
        self.name = self.graph['1']['inputs']['image']
        self.prefix = self.graph['9']['inputs']['filename_prefix'].split('/')[-1]
        self.out = dict(filename=self.prefix+'_00001_.glb',subfolder='mesh',type='output')

    def submit(self):
        self.prepare()
        self.req.side_effect = [dict(name=self.name,type='input',subfolder=''),image(),dict(prompt_id='p123')]
        self.assertEqual(self.call('--submit')['state'],'queued')
        self.assertEqual(self.req.call_args_list[-1].args[1],'/prompt')

    def history(self):
        return {'p123':dict(status=dict(status_str='success',completed=True),
                            outputs={'9':{'3d':[self.out]}})}

    def test_plan_collect_status_and_integrity(self):
        self.submit()
        self.req.side_effect = [{},self.history(),tetra()]
        self.assertEqual(self.call('--collect')['state'],'queued')
        result = self.call('--collect')
        self.assertEqual(result['state'],'downloaded')
        self.assertEqual(Path(result['glb']).read_bytes(),tetra())
        self.assertEqual(self.call(),result)
        Path(result['glb']).write_bytes(tetra()+b'x')
        self.assertRaises(ValueError, self.call)

    def test_never_repeat_prompt_after_unknown_submission(self):
        self.prepare()
        self.req.side_effect = [dict(name=self.name,type='input',subfolder=''),image(),RuntimeError()]
        self.assertRaises(RuntimeError,self.call,'--submit')
        self.assertEqual(self.call()['state'],'unconfirmed')
        self.assertRaises(ValueError,self.call,'--submit')
        self.assertEqual(self.req.call_count,3)

    def test_decline_changed_graph_and_wrong_upload(self):
        self.prepare()
        self.req.side_effect = [dict(name=self.name,type='input',subfolder=''),b'wrong']
        self.assertRaises(ValueError,self.call,'--submit')
        self.assertEqual(self.req.call_count,2)
        (self.folder/'workflow.json').write_text('{}')
        self.assertRaises(ValueError,self.call,'--submit')
        self.assertEqual(self.req.call_count,2)

    def test_server_error_and_untrusted_results_are_not_downloaded(self):
        self.submit()
        self.out['filename']='../stale.glb'
        self.req.side_effect=[self.history()]
        self.assertRaises(ValueError,self.call,'--collect')
        self.assertEqual(self.req.call_count,4)
        self.req.side_effect=[{'p123':{'status':{'status_str':'error','completed':False}}}]
        self.assertRaises(RuntimeError,self.call,'--collect')
        self.assertFalse((self.folder/'model.glb').exists())

    def test_import_and_reject_external_or_invalid_buffers(self):
        for blob in (tetra(images=[dict(uri='bad.jpg')]),tetra()[:-1],tetra(meshes=[]),
                     tetra(bufferViews=[dict(buffer=0,byteOffset=0,byteLength=1_000_000)])):
            self.assertRaises(ValueError,meshgen.check_glb,blob)
        src = self.base/'sample.glb'
        src.write_bytes(tetra())
        result = self.call('--import-glb',src)
        self.assertEqual(result['state'],'imported')
        with self.assertRaises(FileExistsError):
            self.call('--import-glb',src)
        self.req.assert_not_called()

    def test_block_unsafe_name_and_malformed_reference(self):
        self.src.write_bytes(b'bad')
        self.assertRaises(ValueError,self.call,'--reference',self.src)
        self.assertFalse(self.folder.exists())
        args = self.parser.parse_args(['meshgen','../outside','--reference',str(self.src)])
        self.assertRaises(ValueError,meshgen.command,self.root,args)
        self.req.assert_not_called()

    def test_no_redirect_or_unbounded_read(self):
        with patch('bvl.meshgen.http.client.HTTPConnection') as connect:
            server = connect.return_value
            response = server.getresponse.return_value
            response.status = 307
            self.assertRaises(RuntimeError, self.req_before, 'GET','/history/a')
            self.assertEqual(connect.call_args.args[:2],('127.0.0.1',8188))
            response.status = 200
            response.read.return_value = b'12345'
            self.assertRaises(ValueError,self.req_before,'GET','/view',limit=4)
            self.assertEqual(server.close.call_count,2)

    def test_build_reopens_without_source_and_detects_drift(self):
        src = self.base/'sample.glb'
        src.write_bytes(tetra())
        self.call('--import-glb',src)
        def blender(cmd, cwd, **kw):
            self.assertIn('--disable-autoexec',cmd)
            if cmd[-1]=='import':
                self.assertTrue((cwd/'input.glb').is_file())
                (cwd/'model.blend').write_bytes(b'fixture')
                (cwd/'inspection.json').write_text('{"meshes":1}')
            else:
                self.assertFalse((cwd/'input.glb').exists())
        with patch('bvl.meshgen.tools.blender',return_value='blender'), patch('subprocess.run',side_effect=blender):
            info = self.call('--build')
        self.assertEqual(info['state'],'built')
        self.assertEqual(self.call(),info)
        self.assertRaises(ValueError,self.call,'--build')
        Path(info['blend']).write_bytes(b'changed')
        self.assertRaises(ValueError,self.call)
        self.req.assert_not_called()

    def test_output_poll_waits_for_confirmed_history(self):
        self.submit()
        self.req.side_effect=[{},self.history(),tetra()]
        with patch('bvl.meshgen.time.sleep') as sleep:
            result=self.call('--collect','--wait','10')
        self.assertEqual(sleep.call_count,1)
        self.assertEqual(result['state'],'downloaded')
        self.assertEqual(sum(c.args[1]=='/prompt' for c in self.req.call_args_list),1)
