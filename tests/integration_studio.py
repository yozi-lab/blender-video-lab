"""Opt-in Blender geometry and cold-reopen tests. Never render, encode or dispatch."""
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bvl import cli, pipeline, project, tools
from bvl.storage import read_json, write_json


# Generated test geometry inside the Blender process. No external asset inputs.
_CUBE = """
import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
group = bpy.data.collections.new("TestCube")
bpy.context.scene.collection.children.link(group)
bpy.ops.mesh.primitive_cube_add(size=2.0)
cube = bpy.context.object
for other in list(cube.users_collection):
    other.objects.unlink(cube)
group.objects.link(cube)
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1], compress=True)
"""


class StudioIntegration(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def prepare(self, shot):
        source = self.root/'project.json'
        write_json(source, dict(schema=1, id='fixture', version=1, title='静态核验',
                                require_approval=True, shots=[shot],
                                render=dict(width=640, height=360, fps=24, samples=2)))
        return project.create(source, self.root/'runs')

    def check_build(self, run):
        p = project.load(run)
        shot = p['shots'][0]
        folder = run/'shots'/shot['id']
        try:
            packet = pipeline.build(run, p)
        except RuntimeError:
            for log in folder.glob('build-*.log'):
                print(log.read_text()[-1800:])
            raise
        self.assertEqual(packet, pipeline.batch(run, p))
        self.assertTrue((folder/'scene.blend').stat().st_size)
        self.assertFalse((folder/'frames').exists())
        self.assertFalse((run/'mode.json').exists())
        self.assertFalse((run/'film.mp4').exists())
        audit = read_json(folder/'audit.json')
        self.assertIs(audit['passed'], True, audit.get('errors'))
        self.assertEqual(audit['framing']['frames'], shot['frames'])
        self.assertEqual(audit['framing']['failed_frames'], [])
        self.assertEqual(set(audit['framing']['tightest']), {'left', 'bottom', 'right', 'top'})
        return audit['camera']['samples']

    def test_product_uses_frozen_collection_and_baked_orbit(self):
        model = self.root/'source.blend'
        subprocess.run([tools.blender(), '-b', '--factory-startup', '--disable-autoexec',
                        '--python-exit-code', '2', '--python-expr', _CUBE, '--', str(model)],
                       cwd=self.root, check=True)
        with patch.object(cli, 'ROOT', self.root):
            cli.main(['assets', 'add', 'cube@1', '--model', str(model), '--collection', 'TestCube',
                      '--name', 'Cube', '--source', 'test fixture', '--license', 'own',
                      '--usage', 'unit test', '--detail', 'close'])
        run = self.prepare(dict(id='orbit', scene='product', frames=5,
                                instances=[dict(id='hero', model='cube@1', height_m=1)],
                                cinema=dict(position=[2, -6, 2], aim='hero', orbit_deg=25,
                                            focus='hero', f_stop=2.8),
                                framing=dict(subjects=['hero'])))
        # Neither the import source nor the original library is available to build.
        model.rename(self.root/'moved.blend')
        (self.root/'assets').rename(self.root/'moved-library')
        samples = self.check_build(run)
        self.assertEqual([s['frame'] for s in samples], [1, 3, 5])
        self.assertAlmostEqual(samples[0]['fstop'], 2.8, places=5)
        self.assertAlmostEqual(samples[0]['focus_m'], samples[-1]['focus_m'], places=4)
        self.assertGreater(math.dist(samples[0]['position'], samples[-1]['position']), 2)

    def test_orrery_rack_focus_and_zoom_survive_reload(self):
        run = self.prepare(dict(id='rack', scene='orrery', frames=5,
                                cinema=dict(position=[0, -9, 1.79], aim='Sun',
                                            lens_mm=50, end_lens_mm=65, focus='Saturn',
                                            focus_to='Sun', rack=[1, 5], f_stop=2.8,
                                            shutter_deg=180, exposure_ev=-.75),
                                framing=dict(subjects=['Sun', 'Saturn'])))
        samples = self.check_build(run)
        start, middle, end = samples
        camera = read_json(run/'shots/rack/audit.json')['camera']
        self.assertAlmostEqual(camera['shutter_deg'], 180)
        self.assertAlmostEqual(camera['exposure_ev'], -.75)
        # Camera looks down +Y. Its focal plane uses axial depth, not Euclidean range.
        self.assertAlmostEqual(start['focus_m'], 9 + 1.92*math.sin(math.radians(-55)), places=4)
        self.assertAlmostEqual(end['focus_m'], 9, places=4)
        self.assertAlmostEqual(middle['lens_mm'], 57.5, places=4)
        self.assertAlmostEqual(end['lens_mm'], 65, places=4)

    def test_safety_margin_violation_never_publishes(self):
        run = self.prepare(dict(id='cropped', scene='orrery', frames=2,
                                cinema=dict(position=[0, -9, 1.79], aim='Sun'),
                                framing=dict(subjects=['Sun'], safe=[0, 0, .2, .2])))
        with self.assertRaisesRegex(ValueError, '构图'):
            pipeline.build(run, project.load(run))
        self.assertFalse((run/'batch.json').exists())
        self.assertFalse((run/'shots/cropped/scene.blend').exists())
        self.assertFalse((run/'shots/cropped/frames').exists())

    def test_repeated_rotated_asset_fit_and_shared_mesh(self):
        # A rotated octahedron has half the Z span of its rotated bounding box.
        fixture = """
import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
group = bpy.data.collections.new("Facets")
bpy.context.scene.collection.children.link(group)
mesh = bpy.data.meshes.new("Octahedron")
mesh.from_pydata([(1,0,0),(0,1,0),(-1,0,0),(0,-1,0),(0,0,1),(0,0,-1)], [],
                 [(i,(i+1)%4,4) for i in range(4)] + [((i+1)%4,i,5) for i in range(4)])
mesh.update()
group.objects.link(bpy.data.objects.new("Gem", mesh))
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1], compress=True)
"""
        model = self.root/'gems.blend'
        base = [tools.blender(), '-b', '--factory-startup', '--disable-autoexec']
        subprocess.run([*base, '--python-exit-code', '2', '--python-expr', fixture, '--', str(model)],
                       cwd=self.root, check=True)
        with patch.object(cli, 'ROOT', self.root):
            cli.main(['assets', 'add', 'gem@1', '--model', str(model), '--collection', 'Facets',
                      '--name', 'Gem', '--source', 'test fixture', '--license', 'own',
                      '--usage', 'unit test'])
        common = dict(model='gem@1', height_m=1, rotation_deg=[45, 0, 0])
        run = self.prepare(dict(id='pair', scene='product', frames=2,
                                instances=[dict(common, id='a', location=[-1,0,0], move_to=[-.75,0,0]),
                                           dict(common, id='b', location=[1,0,0])],
                                cinema=dict(position=[0,-8,2], aim=[0,0,.5]),
                                framing=dict(subjects=['a','b'])))
        self.check_build(run)
        check = """
import bpy, sys, json
scene = bpy.context.scene
a, b = [scene.objects['__BVL__'+key] for key in ('a','b')]
left, right = [next(m for m in anchor.children_recursive if m.type=='MESH') for anchor in (a,b)]
rows = []
for f in (1,2):
    scene.frame_set(f)
    for anchor, obj in ((a,left), (b,right)):
        points = [obj.matrix_world @ v.co for v in obj.data.vertices]
        z = [p.z for p in points]
        rows.append([anchor.matrix_world.translation.x, sum(p.x for p in points)/len(points),
                     min(z), max(z)-min(z)])
with open(sys.argv[-1], 'x') as out:
    json.dump(dict(shared=left.data == right.data, rows=rows), out)
"""
        report = self.root/'mesh.json'
        subprocess.run([*base, str(run/'shots/pair/scene.blend'), '--python-exit-code', '2',
                        '--python-expr', check, '--', str(report)], cwd=self.root, check=True)
        data = read_json(report)
        self.assertEqual(len(data['rows']), 4)
        self.assertTrue(data['shared'], data)
        for (anchor_x, mesh_x, bottom, height), x in zip(data['rows'], [-1, 1, -.75, 1]):
            self.assertAlmostEqual(anchor_x, x, places=5)
            self.assertAlmostEqual(mesh_x, x, places=5)
            self.assertAlmostEqual(bottom, 0, places=5)
            self.assertAlmostEqual(height, 1, places=5)
