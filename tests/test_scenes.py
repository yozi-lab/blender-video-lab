"""Template validation must work before Blender starts."""
from unittest import TestCase

from bvl.scenes import LEGACY, TEMPLATES, validate


SHOT = dict(id='open', scene='wheel', frames=240, fps=24, samples=8,
            width=1920, height=1080)


class SceneTests(TestCase):
    def test_templates_accept_flat_specs(self):
        self.assertIn('wheel', TEMPLATES)
        self.assertIn('orrery', TEMPLATES)
        for name in LEGACY:
            validate(dict(SHOT, scene=name, frames=1))
            for camera in ('static', 'push', 'orbit', 'detail'):
                validate(dict(SHOT, scene=name, camera=camera, lighting='dusk',
                              palette='porcelain', motion=-0.5, description='旋转'))

    def test_unknown_scene_and_parameters_rejected(self):
        for change in [dict(scene='../other.py'), dict(scene=None), dict(scene=['wheel']),
                       dict(camera='pan'), dict(lighting='flash'), dict(palette='#FFFF00'),
                       dict(output='other.blend'), dict(command='ls'), dict(sample=45)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate({**SHOT, **change})

    def test_bad_motion_and_render_parameters_rejected(self):
        for value in (True, None, {}, '0', 5, -5, float('inf'), float('nan')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate(dict(SHOT, motion=value))
        for value in (None, True, '2', 0, 1.5):
            with self.assertRaises(ValueError):
                validate(dict(SHOT, frames=value))
