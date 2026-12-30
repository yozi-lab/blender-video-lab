"""The draft path only uses a mock Blender process and tiny in-memory fixture images."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from bvl import draft
from bvl.storage import digest
from test_storyboard import image


class DraftTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.run = root/'runs'/'test'
        self.source = self.run/'shots'/'one'/'scene.blend'
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(b'scene')
        self.job = dict(id='one', frames=3, width=64, height=32, samples=8,
                        fps=24, sha256=digest(self.source))
        self.dest = root/'preview'
        self.dest.mkdir()
        self.files = [f'frame_{n:04d}.png' for n in range(1, 4)]
        self.good = image(b'\x10\x20\x30')
        for target, value in [('bvl.tools.blender', 'blender'), ('subprocess.run', None)]:
            mock = patch(target, return_value=value)
            self.addCleanup(mock.stop)
            self.invoke = mock.start()

    def preview(self, width=32, height=16, samples=2):
        draft.render_frames(self.run, self.job, self.dest, width, height, samples)

    def render(self, args, **kwargs):
        scene = next(Path(item) for item in args if item.endswith('.blend'))
        self.assertEqual(scene.read_bytes(), self.source.read_bytes())
        self.assertFalse(scene.samefile(self.source))
        self.assertIn(self.dest.resolve(), scene.parents)
        self.assertEqual(Path(kwargs['cwd']), scene.parent)
        self.assertTrue(kwargs['check'])
        self.assertLess(args.index('--disable-autoexec'), args.index(str(scene)))
        self.assertIn('--factory-startup', args)
        self.assertEqual(args[args.index('-o')+1], '//frame_####')
        self.assertEqual(args[args.index('-s')+1], '1')
        self.assertEqual(args[args.index('-e')+1], '3')
        self.assertEqual(args[args.index('-j')+1], '1')
        self.assertIn('-a', args)
        self.assertEqual(args[args.index('--cycles-device')+1], 'CPU')
        self.assertEqual(kwargs['env']['BVL_DRAFT'], '32 16 2')
        for name in self.files:
            (scene.parent/name).write_bytes(self.good)
        return scene.parent

    def test_isolated_complete_sequence(self):
        before = sorted(self.run.rglob('*'))
        self.invoke.side_effect = self.render
        self.preview()
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()), self.files)
        self.assertEqual(sorted(self.run.rglob('*')), before)
        self.assertEqual(digest(self.source), self.job['sha256'])
        self.invoke.assert_called_once()

    def test_bad_frames_and_failed_process_publish_nothing(self):
        for problem in ('missing', 'corrupt', 'exit'):
            with self.subTest(problem=problem):
                def fake(args, **kwargs):
                    frame = self.render(args, **kwargs)/self.files[-1]
                    if problem == 'missing':
                        frame.unlink()
                    elif problem == 'corrupt':
                        frame.write_bytes(b'bad')
                    else:
                        raise subprocess.CalledProcessError(1, args)
                self.invoke.side_effect = fake
                with self.assertRaises(RuntimeError):
                    self.preview()
                self.assertFalse(list(self.dest.iterdir()))

    def test_refuse_original_and_occupied_paths(self):
        safe = self.dest
        (safe/'keep').write_bytes(b'keep')
        original = self.source.parent/'frames'
        original.mkdir()
        linked = safe.parent/'link'
        linked.symlink_to(original, target_is_directory=True)
        other = self.run.parent/'older'
        other.mkdir()
        (other/'snapshot.json').write_text('{}')
        (other/'proofs').mkdir()
        for dest in (original, linked, other/'proofs', safe):
            self.dest = dest
            with self.subTest(dest=dest), self.assertRaises(ValueError):
                self.preview()
        self.assertEqual((safe/'keep').read_bytes(), b'keep')
        self.invoke.assert_not_called()

    def test_bad_dimensions_samples_frames_and_digest(self):
        for args in [(15, 16, 2), (33, 16, 1), (66, 16, 1), (32, 34, 1),
                     (32, 17, 1), (32, 16, 0), (32, 16, 17), (32, 16, True)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.preview(*args)
        for frames in [0, 10000, True]:
            self.job['frames'] = frames
            with self.assertRaises(ValueError):
                self.preview()
        self.job['frames'] = 3
        self.source.write_bytes(b'drift')
        with self.assertRaises(ValueError):
            self.preview()
        self.invoke.assert_not_called()
        self.assertFalse(list(self.dest.iterdir()))
