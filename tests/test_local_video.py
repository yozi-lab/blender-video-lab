"""No rendering, encoded files, model loading, or real HTTP."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from bvl import local_video as local


INPUT = b'opaque test data, never decoded'
SHA = hashlib.sha256(INPUT).hexdigest()
DEPTH = 'bvl-' + SHA[:16] + '.mp4'
OPTIONS = dict(prompt='verified test', width=832, height=480, frames=120, fps=24,
               depth_file=DEPTH, endpoint='drop_boundary')


class TimeTests(unittest.TestCase):
    def test_legacy_timing_and_explicit_last_sample(self):
        for count, rate, model in [(120,24,81),(216,24,145),(48,16,49),(20,16,21)]:
            with self.subTest(frames=count):
                cfg = dict(OPTIONS, frames=count, fps=rate)
                strict = local.plan(**dict(cfg, endpoint='strict'))
                t = strict['timing']
                self.assertEqual((t['model_frames'], t['output_frames'], t['extra_frames']),
                                 (model,count+1,1))
                self.assertFalse(strict['allowed'])
                selected = local.plan(**cfg)
                self.assertTrue(selected['allowed'])
                w = selected['workflow']
                self.assertEqual(w['boundary']['inputs']['length'],count)
                self.assertEqual(w['vace']['inputs']['length'],model)
                self.assertEqual(('windows' in w),model>81)
                self.assertEqual(('rife' in w),rate==24)
                self.assertNotIn('audio',w['video']['inputs'])
                self.assertEqual(w['video']['inputs']['fps'],rate)
                self.assertEqual(w['save']['inputs']['format'],'mp4')
                self.assertEqual(w['save']['inputs']['codec'],'h264')
                self.assertEqual(w['depth']['inputs']['file'],DEPTH)

    def test_native_and_impossible_edits(self):
        for count,rate in [(121,24),(81,16)]:
            result=local.plan(**dict(OPTIONS,frames=count,fps=rate,endpoint='strict'))
            self.assertTrue(result['allowed'])
            self.assertNotIn('boundary',result['workflow'])
        for count in (118,119,122,123):
            self.assertFalse(local.plan(**dict(OPTIONS,frames=count))['allowed'])
        self.assertFalse(local.plan(**dict(OPTIONS,width=830))['allowed'])
        self.assertFalse(local.plan(**dict(OPTIONS,fps=30))['allowed'])

    def test_plan_rejects_injected_or_unbounded_parameters(self):
        for change in [dict(prompt=' '),dict(steps=True),dict(seed=-1),dict(height=1),
                       dict(frames=0),dict(endpoint='retime'),dict(depth_file='http://example.org/a.mp4'),
                       dict(depth_file='../depth.mp4'),dict(depth_file='x.mp4 [output]'),
                       dict(depth_file='C:\\file.mp4')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                local.plan(**dict(OPTIONS, **change))
        with self.assertRaises(TypeError):
            local.plan(**OPTIONS, workflow={})


def response(data,status=200):
    raw = data if isinstance(data,bytes) else json.dumps(data).encode()
    result=io.BytesIO(raw)
    result.status=status
    return result


class LoopbackTests(unittest.TestCase):
    def setUp(self):
        network = patch('http.client.HTTPConnection')
        self.connect=network.start()
        self.addCleanup(network.stop)
        self.conn=self.connect.return_value
        self.send=self.conn.request
        self.history=self.conn.getresponse

    def test_no_connection_for_unapproved_or_ambiguous(self):
        for kw in ({}, {'approved':1}, {'approved':True,'expected_sha256':'0'*64}):
            with self.assertRaises(ValueError):
                local.submit(**OPTIONS,**kw)
        with self.assertRaises(ValueError):
            local.submit(**dict(OPTIONS,endpoint='strict'),approved=True,expected_sha256=SHA)
        with self.assertRaises(ValueError):
            local.upload_depth(Path('missing.mp4'),SHA)
        with self.assertRaises(ValueError):
            local.query('../delete')
        self.connect.assert_not_called()

    def test_create_then_verify_by_bytes(self):
        self.history.side_effect=[response(dict(name=DEPTH,type='input',subfolder='')),
                                  response(INPUT)]
        with tempfile.TemporaryDirectory() as tmp:
            # Stub a local file read. No media is created.
            src=Path(tmp)/'input.mp4'
            with patch.object(local,'_read_depth',return_value=INPUT):
                self.assertEqual(local.upload_depth(src,SHA,approved=True),DEPTH)
        self.assertEqual(self.send.call_args_list[0].args[:2],('POST','/upload/image'))
        self.assertIn(b'false', self.send.call_args_list[0].kwargs['body'])
        self.assertIn('type=input',self.send.call_args_list[1].args[1])
        for call in self.connect.call_args_list:
            self.assertEqual(call.args[:2],('127.0.0.1',8188))

    def test_remote_mismatch_and_redirect_block_queue(self):
        for reply in [response(b'bad'),response(b'secret message',302)]:
            with self.subTest(status=reply.status):
                self.history.side_effect=[reply]
                self.send.reset_mock()
                with self.assertRaises((ValueError,RuntimeError)) as error:
                    local.submit(**OPTIONS,approved=True,expected_sha256=SHA)
                self.assertNotIn('secret message', str(error.exception))
                self.assertEqual(self.send.call_count,1)
                self.assertEqual(self.send.call_args.args[0],'GET')

    def test_submit_always_rebuilds_typed_graph(self):
        self.history.side_effect=[response(INPUT),response(dict(prompt_id='task-1'))]
        result=local.submit(**OPTIONS, approved=True,expected_sha256=SHA)
        self.assertEqual(result,{'id':'task-1','status':'queued'})
        call=self.send.call_args
        self.assertEqual(call.args[:2],('POST','/prompt'))
        self.assertEqual(json.loads(call.kwargs['body'])['prompt'],local.plan(**OPTIONS)['workflow'])

    def test_query_no_echo_of_unknown_fields(self):
        output = dict(save={'images':[dict(type='output',subfolder='bvl',filename='test.mp4')]})
        histories=[{}, {'status':dict(completed=False,status_str='error'), 'detail':'secret'},
                   {'status':dict(completed=True,status_str='success'), 'outputs':output}]
        self.history.side_effect=[response({'task-1': row} if row else {}) for row in histories]
        for state in ['unknown','failed','succeeded']:
            result=local.query('task-1')
            self.assertEqual(result['status'],state)
            self.assertNotIn('secret',str(result))
        self.assertEqual(result['files'],['bvl/test.mp4'])
        with self.assertRaises(RuntimeError):
            self.history.side_effect=[response({'task-1':dict(status=dict(completed=True,status_str='success'),
                outputs={'save':{'videos':[dict(type='output',subfolder='..',filename='file.mp4')]}})})]
            local.query('task-1')
