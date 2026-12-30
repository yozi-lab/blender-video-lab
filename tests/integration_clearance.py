"""Local Blender integration, including an interior-frame collision and a lifted foot."""
import argparse
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from bvl import clearance, tools
from bvl.storage import read_json, write_json


SCENE = """
import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.frame_end = 3
def cube(name, xyz):
    bpy.ops.mesh.primitive_cube_add(size=1, location=xyz)
    obj = bpy.context.object
    obj.name = name
    obj.scale = (1.4, 1, 1)
    return obj
foot = cube('Foot', (0,0,1))
cube('Floor', (0,0,0))
wall = cube('Wall', (2,0,1))
curve = bpy.data.curves.new('Water', 'CURVE')
curve.dimensions = '3D'
curve.bevel_depth = .1
curve.bevel_resolution = 2
spline = curve.splines.new('POLY')
spline.points.add(1)
spline.points[0].co = (-3, 2, 1, 1)
spline.points[1].co = (3, 2, 1, 1)
scene.collection.objects.link(bpy.data.objects.new('Pipe', curve))
for f in [1, 2, 3]:
    foot.location.z = 1.05 if f == 2 else 1
    foot.keyframe_insert('location', frame=f)
    wall.location.x = .9 if f == 2 else 2
    wall.keyframe_insert('location', frame=f)
    wall.hide_render = (f != 2)
    wall.keyframe_insert('hide_render', frame=f)
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])
"""


class ClearanceIntegration(unittest.TestCase):
    def test_real_evaluated_motion_and_bound_receipt(self):
        parser = argparse.ArgumentParser()
        clearance.register(parser.add_subparsers(dest='action', required=True))
        with TemporaryDirectory() as temp:
            root = Path(temp)
            src = root/'motion.blend'
            plan = root/'plan.json'
            subprocess.run([tools.blender(), '-b', '--factory-startup', '--disable-autoexec',
                            '--python-exit-code', '1', '--python-expr', SCENE, '--', str(src)],
                           check=True, stdout=subprocess.DEVNULL)
            config = dict(frames=[1, 3], checks=[
                dict(id='foot', kind='contact', moving=['Foot'], against=['Floor'], tolerance_m=.001),
                dict(id='wall', kind='clearance', moving=['Foot'], against=['Wall'],
                     minimum_m=.01, frames=[2, 2], surface=True)])
            write_json(plan, config)

            def call(name, *args):
                return clearance.command(root, parser.parse_args(
                    ['clearance', name, '--blend', str(src), '--plan', str(plan), *args]))

            with self.assertRaisesRegex(ValueError, '未通过'):
                call('blocked')
            blocked = read_json(root/'clearance/blocked/report.json')['checks']
            self.assertEqual(blocked['wall']['intersections'], 1)
            self.assertEqual(blocked['foot']['failed_frames'], 1)
            self.assertAlmostEqual(blocked['foot']['worst']['gap_m'], .05, places=5)
            with self.assertRaisesRegex(ValueError, '未通过'):
                call('blocked', '--check')

            config['checks'][0]['frames'] = [1, 1]
            config['checks'][1].update(against=['Floor'], frames=[2, 2], surface=False)
            config['checks'].append(dict(id='pipe', kind='clearance', moving=['Foot'],
                                         against=['Pipe'], minimum_m=.5, surface=True))
            write_json(plan, config)
            result = call('ok')
            self.assertEqual(result['checks']['pipe']['samples'], 3)
            self.assertAlmostEqual(result['checks']['pipe']['worst']['gap_m'], 1.4, places=4)
            self.assertEqual(result, call('ok', '--check'))
            self.assertTrue(result['passed'])
            with self.assertRaises(FileExistsError):
                call('ok')
            config['checks'][0]['tolerance_m'] = .1
            write_json(plan, config)
            with self.assertRaises(ValueError):
                call('ok', '--check')
            with (root/'clearance/ok/samples.jsonl').open('ab') as out:
                out.write(b' ')
            with self.assertRaises(ValueError):
                clearance.require(root, 'ok', src)
