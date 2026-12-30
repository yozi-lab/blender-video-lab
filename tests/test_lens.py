"""The camera contract and timing must be testable outside Blender."""
import unittest

from bvl.scenes import lens


class LensTests(unittest.TestCase):
    def test_camera_exposure_and_shutter(self):
        cfg = dict(position=[0,-3,2], shutter_deg=180, exposure_ev=-.75)
        lens.validate(cfg, 12)
        for changes in [dict(shutter_deg=361), dict(exposure_ev=True), dict(exposure_ev=12)]:
            with self.assertRaises(ValueError):
                lens.validate({**cfg,**changes},12)

    def test_vertical_crossing_without_roll_flip(self):
        for z in (1, -1):
            for frames in (2, 3, 4, 5):
                # In the two-frame case neither direction is near vertical
                # (abs(z) of the unit direction is about 0.894).
                cfg = dict(position=[0, -.5, z], end=[0, .5, z], aim=[0, 0, 0])
                poses = list(lens.trajectory(cfg, frames))
                self.assertEqual(lens.right_axes(poses, orbit=False), [(1, 0, 0)] * frames)

    def test_overhead_start_and_wide_orbit_keep_intended_azimuth(self):
        start = dict(position=[0, 0, 1], end=[1, 0, 1], aim=[0, 0, 0])
        axes = lens.right_axes(lens.trajectory(start, 3), orbit=False)
        self.assertEqual(axes, [(0, 1, 0)] * 3)
        orbit = dict(position=[0, -.1, 1], orbit_deg=120, aim=[0, 0, 0])
        axes = lens.right_axes(lens.trajectory(orbit, 2), orbit=True)
        self.assertAlmostEqual(axes[1][0], -.5)
        self.assertAlmostEqual(axes[1][1], 3**.5 / 2)

    def test_dolly_zoom_and_timing(self):
        camera = dict(position=[0,-8,2], end=[0,-4,2], aim=[0,0,2],
                      lens_mm=60, end_lens_mm=30)
        moves = list(lens.trajectory(camera, 5))
        self.assertEqual([m.position[1] for m in moves], [-8,-7.375,-6,-4.625,-4])
        self.assertEqual([m.lens_mm for m in moves], [60,55.3125,45,34.6875,30])
        self.assertEqual(moves[2].aim, (0,0,2))
        self.assertIsNone(moves[2].focus_distance)
        linear = list(lens.trajectory(dict(camera,ease='linear'), 5))
        self.assertEqual(linear[1].position[1], -7)

    def test_orbit_tracks_moving_anchor(self):
        cfg = dict(position=[0,-5,2], orbit_deg=90, aim_offset=[0,0,1], dof=True)
        self.assertEqual(lens.anchors(cfg), {'subject'})
        path = list(lens.trajectory(cfg, 5, lambda i: {'subject':(i-1,0,1)}))
        self.assertAlmostEqual(path[0].position[1], -5)
        self.assertAlmostEqual(path[-1].position[0], 9)
        self.assertAlmostEqual(path[-1].position[1], 0)
        for state in path:
            self.assertAlmostEqual(state.focus_distance, 5)

    def test_rack_focus_uses_actual_depth_not_radius(self):
        cfg = dict(position=[0,0,0], aim='aim', focus='near target',
                   focus_to='far', rack=[2,4], f_stop=1.4)
        self.assertEqual(lens.anchors(cfg), {'aim','near target','far'})
        def at(i):
            return {'aim':(0,10,0), 'near target':(3,i+2,1), 'far':(0,i+8,0)}
        states = list(lens.trajectory(cfg, 5, at))
        self.assertEqual([s.focus_distance for s in states], [3,4,8,12,13])
        self.assertEqual({s.aim for s in states}, {(0,10,0)})

    def test_one_frame_top_down(self):
        cfg = dict(position=[0,0,8], aim=[0,0,0], dof=True, blades=7, roll_deg=35)
        states = list(lens.trajectory(cfg, 1))
        self.assertEqual(len(states), 1)
        self.assertEqual(states[0].focus_distance, 8)
        self.assertEqual(states[0].lens_mm, 50)
        for key, value in [('end',[0,0,3]), ('orbit_deg',90), ('end_lens_mm',60)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                lens.validate({**cfg, key:value}, 1)

    def test_reject_invalid_inputs(self):
        for invalid in (None, {}, [], 'push'):
            with self.assertRaises(ValueError):
                lens.validate(invalid, 48)
        for options in [
                dict(position=[0,0]), dict(position=[0,True,0]), dict(aim=''),
                dict(aim='../asset'), dict(focus='   '), dict(focus=['x',0,0]),
                dict(lens_mm=0), dict(end_lens_mm=float('nan')), dict(sensor_mm=True),
                dict(do_not_track=True), dict(f_stop=0), dict(dof='yes'),
                dict(blades=2), dict(blades=3.5), dict(dof=False, focus='target'),
                dict(orbit_deg=60, end=[1,0,0]), dict(ease='overshoot'),
                dict(focus_to='x'), dict(rack=[1,4]), dict(rack=[4,1],focus_to='x'),
                dict(rack=[0,4],focus_to='x'), dict(rack=[1,8],focus_to='x'),
                dict(rack=[1,True],focus_to='x'),dict(clip_start=1,clip_end=0.9),
                dict(shift_y=float('inf')),dict(roll_deg=10**500),
                dict(orbit_deg=1000), dict(end_lens_mm=None),dict(blades=False)]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                lens.validate({'position':[0,-4,1], **options}, 5)

    def test_plan_rejects_singular_paths_before_blender(self):
        for options in [dict(aim=[0,0,0]), dict(aim=[0,0,2],orbit_deg=-10),
                        dict(aim=[0,0,1],end=[0,0,2]), dict(aim=[0,2,0],focus=[0,-1,0])]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                lens.validate({'position':[0,0,0],**options}, 4)

    def test_reject_unusable_geometry(self):
        for options in [
                dict(aim=[0,0,0]), dict(aim=[0,0,1],orbit_deg=45),
                dict(aim=[0,0,1], end=[0,0,2]),dict(aim=[0,1,0],focus=[0,-5,0]),
                dict(aim=[0,1,0],focus=[0,0,3]), dict(aim=[0,1,0],clip_end=.5)]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                list(lens.trajectory({'position':[0,0,0],**options}, 4))
        with self.assertRaisesRegex(ValueError, 'subject'):
            list(lens.trajectory({'position':[0,1,2]}, 9, lambda i:{}))
        with self.assertRaisesRegex(ValueError, 'F2'):
            list(lens.trajectory({'position':[0,0,0]}, 9,
                                 lambda i:{'subject':(0,2-i,0)}))
