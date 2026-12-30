"""Offline timeline and diagnostic tests. No movie is made."""
from copy import deepcopy
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bvl import cuts
from test_storyboard import image


def piece(name, first, last, **extras):
    return {'shot':name, 'in':first, 'out':last, **extras}


class CutTests(unittest.TestCase):
    def setUp(self):
        self.frames = {'wide':[30, 30, 30, 100, 110], 'near':[175, 90, 80, 80]}
        self.project = dict(render=dict(fps=16, width=32, height=16),
                            shots=[dict(id=k,frames=len(v),subtitle=k) for k,v in self.frames.items()])
        self.run = Path('/nonexistent')
        self.event = dict(shot='wide',frame=4,label='动作')
        def decode(run, key, start, count):
            return [bytes([value])*16 for value in self.frames[key][start-1:start-1+count]]
        stub = patch('bvl.cuts._decode',side_effect=decode)
        self.decode = stub.start()
        self.addCleanup(stub.stop)

    def analyze(self, **spec):
        return cuts.analyze(self.run,self.project,spec)

    def test_default_keeps_holds_and_cuts_are_separate(self):
        old = deepcopy(self.project)
        a = self.analyze()
        self.assertEqual(a['mode'], 'original')
        self.assertEqual(self.project, old)
        self.assertEqual(a['total'],9)
        self.assertEqual(a['shots'][0]['duplicates'],[[2,3]])
        self.assertEqual(a['cuts'],[dict(at=6,left='wide',right='near',delta=65)])
        self.assertEqual(a['shots'][0]['peak_frame'],4)
        self.assertEqual(a['shots'][1]['flicker'],[])
        self.assertIn('00:00:00,313 --> 00:00:00,563', a['srt'])

    def test_budget_trims_edges_only_with_protected_event(self):
        a = self.analyze(events=[self.event],target_frames=6)
        self.assertEqual(a['mode'],'auto')
        self.assertEqual([(c['in'],c['out']) for c in a['clips']],[(3,5),(1,3)])
        self.assertEqual(a['total'],6)
        self.assertEqual(a['events'][0]['global'],2)
        self.assertEqual(a['cuts'][0]['at'],4)
        self.assertTrue(a['clips'][0]['reason'])
        interval = piece('wide',1,4)
        a = self.analyze(target_frames=8, protect=[interval])
        self.assertEqual(a['clips'][0]['in'],1)
        with self.assertRaises(ValueError):
            self.analyze(target_frames=4,protect=[interval])

    def test_flash_black_and_dropped_shot(self):
        self.frames['wide']=[80,80,0,80,88]
        a=self.analyze(clips=[piece('wide',2,5,subtitle='改')])
        self.assertEqual(a['shots'][0]['black'],[[3,3]])
        self.assertEqual(a['shots'][0]['flicker'],[[3,3]])
        self.assertEqual(a['cuts'],[])
        self.assertIn('改',a['srt'])
        self.assertNotIn('near',a['srt'])

    def test_reorder_and_retime_subtitles(self):
        a=self.analyze(clips=[piece('near',2,4),piece('wide',3,5,subtitle='')],events=[self.event])
        self.assertEqual(a['events'][0]['global'],5)
        self.assertEqual(a['clips'][1]['last'],6)
        self.assertEqual(a['cuts'][0],dict(at=4,left='near',right='wide',delta=50))
        self.assertEqual(a['srt'].strip(),'1\n00:00:00,000 --> 00:00:00,188\nnear')
        self.assertEqual(a['mode'],'edl')

    def test_invalid_inputs(self):
        for spec in [dict(events=[self.event],clips=[piece('near',1,4)]),dict(clips=[]),
                     dict(clips=[piece('wide',1,8)]),dict(clips=[piece('wide',2,1)]),
                     dict(clips=[piece('../x',1,1)]),dict(clips=[piece('wide',True,2)]),
                     dict(clips=[piece('wide',1,2,speed=2)]),dict(protect=[{}]),
                     dict(clips=[piece('wide',1,5)],target_frames=2),
                     dict(target_frames=1),dict(target_frames=10),dict(target_frames=True),
                     dict(events=[dict(self.event,frame=6)]),dict(events=[dict(self.event,shot='gone')]),
                     dict(clips=[piece('near',1,3,subtitle='<i>x')]),dict(unknown=1)]:
            with self.subTest(spec=spec),self.assertRaises(ValueError):
                self.analyze(**spec)

    def test_single_still(self):
        self.project['shots']=[dict(id='near',frames=1)]
        self.assertEqual(self.analyze()['shots'][0]['peak_frame'],None)


@unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg not installed')
class RealPNG(unittest.TestCase):
    def test_input_only(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/'shots'/'wide'/'frames'
            path.mkdir(parents=True)
            for n,v in enumerate([100,100,0,100],1):
                (path/f'frame_{n:04d}.png').write_bytes(image(bytes([v]*3)))
            project=dict(render=dict(fps=24,width=32,height=16),shots=[dict(id='wide',frames=4)])
            before=list(root.rglob('*'))
            result=cuts.analyze(root,project,{})
            self.assertEqual(result['shots'][0]['black'],[[3,3]])
            self.assertEqual(result['shots'][0]['duplicates'],[[2,2]])
            self.assertEqual(before,list(root.rglob('*')))
            (path/'frame_0002.png').unlink()
            with self.assertRaises((ValueError,FileNotFoundError)):
                cuts.analyze(root,project,{})
