"""Read-only motion contracts with no renderer or network."""
import math
from pathlib import Path
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory

from bvl import motion
from bvl.scenes.motion_probe import Track, Foot, _event
from bvl.storage import digest, write_json


class MotionTests(unittest.TestCase):
    def test_contiguous_alerts_can_overlap_other_shorter_alerts(self):
        events = []
        _event(events, 'slide', 'foot', 5, .07, .01)
        _event(events, 'floating', 'foot', 5, .03, .01)
        _event(events, 'slide', 'foot', 6, .09, .01)
        _event(events, 'slide', 'foot', 7, .05, .01)
        self.assertEqual(len(events), 2)
        self.assertEqual((events[0]['start'], events[0]['frame'], events[0]['end']), (5,6,7))

    def test_single_frame_ground_does_not_claim_no_slide(self):
        foot = Foot(dict(object='heel', z=0, gap_m=.01, slide_m=.02), [])
        foot.add(1, [(0,0,0)])
        self.assertIsNone(foot.result()['maxSlide'])
    def test_motion_units_shortest_rotation_and_exact_frames(self):
        events = []
        track = Track('mock', 2, {'max_speed': 3, 'max_step_deg': 10, 'max_acceleration': 2}, events)
        track.add(1, (0,0,0), (1,0,0,0))
        track.add(2, (1,0,0), (-1,0,0,0))
        track.add(3, (3,0,0), (math.cos(.25),0,0,math.sin(.25)))
        data = track.result()
        self.assertEqual(data['maxSpeed'], 4)
        self.assertEqual(data['maxAcceleration'], 4)
        self.assertAlmostEqual(data['maxStepDeg'], math.degrees(.5), places=4)
        self.assertEqual([e['frame'] for e in events], [3,3,3])

    def test_one_pose_is_not_motion(self):
        track = Track('mock', 24, {}, [])
        track.add(1, (0,0,0), (1,0,0,0))
        self.assertIsNone(track.result()['maxSpeed'])
        self.assertIsNone(track.result()['maxStepDeg'])

    def test_ground_slide_and_penetration(self):
        events = []
        foot = Foot(dict(object='heel', z=0, gap_m=.01, slide_m=.02), events)
        foot.add(1, [(0,0,0),(0,0,.2)])
        foot.add(2, [(.01,0,0),(.3,0,.2)])
        foot.add(3, [(.03,0,-.02),(.3,0,.2)])
        self.assertEqual({e['kind'] for e in events}, {'slide','penetration'})
        self.assertEqual(foot.result()['maxSlide'],.03)

    def test_bad_rules_never_start_blender(self):
        bad = [{'objects':['../oops']}, {'camera':{'max_speed':False}},
               {'limits':{'max_acceleration':math.inf}}, {'unknown':[]},
               {'pairs':[dict(a='a',b='a',mode='clear')]},
               {'pairs':[dict(a='a',b='b',mode='clear',end=12)]},
               {'ground':[dict(object='foot',start=3,end=2)]}]
        for value in bad:
            with self.subTest(value=value), self.assertRaises(ValueError):
                motion.rules(value, 10)

    def test_global_time_and_no_source_writes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = []
            for key in ('first','second'):
                folder = root/'shots'/key
                folder.mkdir(parents=True)
                scene=folder/'scene.blend'
                scene.write_bytes(b'fake')
                jobs.append(dict(id=key,sha256=digest(scene),frames=20))
            def fake(argv,**kwargs):
                self.assertIn('--disable-autoexec',argv)
                self.assertNotIn('-a',argv)
                self.assertNotIn('-f',argv)
                write_json(Path(argv[-1]),dict(camera={},objects={},ground=[],pairs=[],coverage={},
                    issues=[dict(frame=2,kind='angle',value=21,limit=15,target='Camera')]))
            packet=dict(jobs=jobs,blender='5.2.6')
            p=dict(render=dict(fps=16))
            with patch('bvl.motion.review._archive',return_value=(p,packet,{})), \
                    patch('bvl.tools.blender',return_value='blender'), \
                    patch('subprocess.run',side_effect=fake):
                result=motion.analyze(root,{})
                self.assertEqual([e['global'] for e in result['issues']],[2,22])
                self.assertEqual(result['status'],'review')
                self.assertEqual(len(list(root.rglob('*.json'))),0)
                with self.assertRaises(ValueError):
                    motion.analyze(root,{'unknown':{}})
