from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from bvl import pipeline, project
from bvl.storage import lock, read_json, write_json

ROOT = Path(__file__).resolve().parents[1]


class PipelineTests(TestCase):
    def setUp(self):
        audit = patch('bvl.inspection.inspect', return_value={'passed':True})
        audit.start()
        self.addCleanup(audit.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = project.create(ROOT/'examples/clockwork/project.json', Path(temp.name))
        self.p = project.load(self.run_dir)

    def fake(self, argv, **kwargs):
        Path(argv[-2]).write_bytes(b'BLENDER')

    @patch('bvl.tools.version', return_value='5.2.6')
    def test_resume_and_integrity(self, version):
        with patch('bvl.tools.blender', return_value='blender'), patch(
                'bvl.pipeline.subprocess.run', side_effect=self.fake) as runner:
            first = pipeline.build(self.run_dir, self.p)
            self.assertEqual(len(first['jobs']), 2)
            self.assertEqual(first['jobs'][1]['frames'], self.p['shots'][1]['frames'])
            self.assertEqual(pipeline.build(self.run_dir, self.p), first)
            self.assertEqual(runner.call_count, 2)
            path = self.run_dir/'shots'/first['jobs'][0]['id']/'scene.blend'
            path.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                pipeline.batch(self.run_dir, self.p)
            with self.assertRaises(ValueError):
                pipeline.build(self.run_dir, self.p)

    def test_lock_and_mode(self):
        with lock(self.run_dir):
            with self.assertRaises(RuntimeError), lock(self.run_dir):
                self.fail('concurrent write')
        with lock(self.run_dir):
            pipeline.bind(self.run_dir, 'remote')
            pipeline.bind(self.run_dir, 'remote')
            with self.assertRaises(ValueError):
                pipeline.bind(self.run_dir, 'CPU')

    def test_do_not_finish_partial_run(self):
        with self.assertRaises((ValueError, OSError)):
            pipeline.finish(self.run_dir, self.p)
        self.assertFalse((self.run_dir/'film.mp4').exists())

    @patch('bvl.tools.blender', return_value='blender')
    @patch('bvl.tools.version', return_value='5.2.6')
    def test_proof_does_not_bind_final_device(self, *_):
        with patch('bvl.pipeline.subprocess.run', side_effect=self.fake):
            pipeline.build(self.run_dir, self.p)
        with patch('bvl.pipeline.render.render') as draw:
            pipeline.local(self.run_dir, self.p, proof=True)
            self.assertEqual(draw.call_args.args[1], self.run_dir/'proofs/CPU/orbit')
            self.assertEqual(draw.call_args.kwargs['numbers'], [14])
        self.assertFalse((self.run_dir/'mode.json').exists())
        pipeline.bind(self.run_dir, 'remote')

    @patch('bvl.tools.blender', return_value='blender')
    @patch('bvl.tools.version', return_value='5.2.6')
    def test_expanded_proofs_and_events_are_isolated(self, *_):
        with patch('bvl.pipeline.subprocess.run', side_effect=self.fake):
            pipeline.build(self.run_dir, self.p)
        with patch('bvl.pipeline.render.render') as draw:
            pipeline.local(self.run_dir, self.p, proof=True, keyframes_by_shot={})
            self.assertEqual([call.kwargs['numbers'] for call in draw.call_args_list],
                             [[1, 10, 20], [1, 14, 28]])
            draw.reset_mock()
            pipeline.local(self.run_dir, self.p, 'OPTIX', 'orbit', True,
                           keyframes_by_shot={'orbit': [21, 11, 14, 11]})
            draw.assert_called_once()
            self.assertEqual(draw.call_args.args[1], self.run_dir/'proofs/OPTIX/orbit')
            self.assertEqual(draw.call_args.kwargs['numbers'], [1, 11, 14, 21, 28])
        self.assertFalse((self.run_dir/'mode.json').exists())
        self.assertFalse((self.run_dir/'shots/orbit/frames').exists())

    @patch('bvl.tools.blender', return_value='blender')
    @patch('bvl.tools.version', return_value='5.2.6')
    def test_bad_events_never_start_a_partial_render(self, *_):
        with patch('bvl.pipeline.subprocess.run', side_effect=self.fake):
            pipeline.build(self.run_dir, self.p)
        with patch('bvl.pipeline.render.render') as draw:
            for events, only, proof in [
                ({'orbit': [29]}, None, True), ({'orbit': [0]}, None, True),
                ({'orbit': [True]}, None, True), ({'orbit': 1}, None, True),
                ({'bad': [1]}, None, True), ({'tick': [1]}, 'orbit', True),
                ({}, 'missing', True), ({}, None, False), ([], None, True),
            ]:
                with self.subTest(events=events, only=only, proof=proof), self.assertRaises(ValueError):
                    pipeline.local(self.run_dir, self.p, only=only, proof=proof, keyframes_by_shot=events)
            draw.assert_not_called()
        self.assertFalse((self.run_dir/'mode.json').exists())
        self.assertFalse((self.run_dir/'proofs').exists())

    def test_unverified_movie_never_adopted(self):
        (self.run_dir/'film.mp4').write_bytes(b'not ours')
        with patch('bvl.pipeline.batch'), patch('bvl.pipeline.edit.verify', return_value={}):
            with self.assertRaises(ValueError):
                pipeline.finish(self.run_dir, self.p)
        self.assertFalse((self.run_dir/'quality.json').exists())
