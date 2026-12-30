"""Audit math and policy. Real cold-open tests run separately in Blender."""
from types import SimpleNamespace as NS
from unittest import TestCase

from bvl.scenes import audit


class AuditTests(TestCase):
    def settings(self):
        spec = dict(width=640, height=320, fps=24, samples=8, frames=12)
        render = NS(engine='CYCLES', fps=24, fps_base=1, resolution_x=640,
                    resolution_y=320, resolution_percentage=100, use_border=False,
                    pixel_aspect_x=1, pixel_aspect_y=1,
                    image_settings=NS(file_format='PNG', color_mode='RGB', color_depth='8'))
        scene = NS(frame_start=1, frame_end=12, frame_step=1, render=render, cycles=NS(samples=8))
        return scene, spec

    def test_reopen_checks_start_step_and_scaled_resolution(self):
        scene, spec = self.settings()
        self.assertFalse(audit.settings_errors(scene, spec))
        scene.frame_start, scene.frame_end = 2, 13
        scene.frame_step = 2
        scene.render.resolution_percentage = 50
        self.assertGreaterEqual(len(audit.settings_errors(scene, spec)), 2)

    def test_worker_expects_rgb8(self):
        scene, spec = self.settings()
        for name, value in [('color_mode', 'RGBA'), ('file_format', 'OPEN_EXR'), ('color_depth', '16')]:
            old = getattr(scene.render.image_settings, name)
            setattr(scene.render.image_settings, name, value)
            self.assertTrue(audit.settings_errors(scene, spec))
            setattr(scene.render.image_settings, name, old)
        scene.render.fps_base = 1.001
        scene.cycles.samples = 6
        self.assertGreaterEqual(len(audit.settings_errors(scene, spec)), 2)

    def test_border_is_not_full_frame(self):
        scene, spec = self.settings()
        scene.render.use_border = True
        self.assertTrue(audit.settings_errors(scene, spec))

    def test_clip_planes_are_independent_from_safe_margins(self):
        safe = (.05, .10, .8, .95)
        self.assertEqual(audit.violations((.05, .1, .8, .95, 1, 5), safe, 1, 5), [])
        self.assertEqual(audit.violations((.2, .09, .81, .91, -1, 6), safe, 1, 5),
                         ['bottom','right','near','far'])

    def test_box_warning_can_be_cleared_by_vertices(self):
        stats = audit.Framing([.05, .05, .95, .95])
        stats.record(1, 'Ring', (.3, .2, .98, .85, 3, 4), .1, 100,
                     lambda: (.32, .24, .91, .8, 3, 4))
        self.assertEqual(stats.failed_frames, set())
        self.assertEqual(stats.vertex_rechecks, 1)
        self.assertEqual(stats.tightest['right']['frame'], 1)
        self.assertAlmostEqual(stats.tightest['right']['value'], .91)
        stats.record(2, 'Ring', (.4, .3, .90, .7, 3, 4), .1, 100, self.fail)
        stats.record(3, 'Ring', (.4, .3, 1.1, .7, 3, 4), .1, 100,
                     lambda: (.41, .32, 1.01, .69, 3, 4))
        self.assertEqual(stats.failed_frames, {3})
        self.assertEqual(stats.tightest['right']['frame'], 3)

    def test_disk_or_unbaked_cache_rejected(self):
        self.assertTrue(audit.unsafe_cache(NS(is_baked=False, use_disk_cache=False)))
        self.assertTrue(audit.unsafe_cache(NS(is_baked=True, use_disk_cache=True)))
        self.assertFalse(audit.unsafe_cache(NS(is_baked=True, use_disk_cache=False)))
