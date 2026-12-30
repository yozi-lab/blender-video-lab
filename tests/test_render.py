"""Render contracts tested without Blender or a GPU."""
import os
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from bvl.render import missing, render, valid_png


def chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))


def png(raw=bytes(14)):
    header = struct.pack('>IIBBBBB', 2, 2, 8, 2, 0, 0, 0)
    pixels = zlib.compress(raw)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) +
            chunk(b'IDAT', pixels[:2]) + chunk(b'IDAT', pixels[2:]) + chunk(b'IEND', b''))


class RenderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.shot = Path(tmp.name)
        self.scene = self.shot / 'scene.blend'
        self.scene.write_bytes(b'scene')
        self.frames = self.shot / 'frames'
        self.spec = dict(frames=3, fps=24, samples=2, width=2, height=2)

    def test_readable_rgb_not_just_png_signature(self):
        path = self.shot / 'test.png'
        good = png()
        path.write_bytes(good)
        self.assertTrue(valid_png(path, 2, 2))
        self.assertFalse(valid_png(path, 2, 3))
        for bad in [good[:-2], good + b'extra', good[:-1] + b'x', png(bytes(13)),
                    png(bytes(15)), png(bytes([5]) + bytes(13)), b'other']:
            path.write_bytes(bad)
            self.assertFalse(valid_png(path, 2, 2))

    @patch('bvl.render.subprocess.run')
    def test_recover_partial_batch_then_skip_valid_and_repair_corrupt(self, run):
        good = self.frames / 'frame_0002.png'

        def interrupt(args, **kwargs):
            good.write_bytes(png())
            raise subprocess.CalledProcessError(1, args)

        run.side_effect = interrupt
        with self.assertRaises((RuntimeError, subprocess.CalledProcessError)):
            render('blender', self.shot, self.spec, 'OPTIX')
        self.assertEqual(missing(self.shot, self.spec), [1, 3])
        self.assertEqual(good.read_bytes(), png())
        (self.frames / 'frame_0003.png').write_bytes(b'broken')

        def resume(args, **kwargs):
            self.assertIn('--disable-autoexec', args[:args.index('-E')])
            self.assertEqual(args[args.index('-f') + 1], '1,3')
            self.assertEqual(args[args.index('--cycles-device') + 1], 'OPTIX')
            self.assertNotIn('-P', args)
            for n in (1, 3):
                (self.frames / f'frame_{n:04d}.png').write_bytes(png())

        events = []
        run.side_effect = resume
        render('blender', self.shot, self.spec, 'OPTIX', lambda *args: events.append(args))
        self.assertEqual(events[-1], (3, 3))
        render('blender', self.shot, self.spec, 'OPTIX')
        self.assertEqual(run.call_count, 2)
        with self.assertRaises(ValueError):
            render('blender', self.shot, self.spec, 'CPU')
        self.scene.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            render('blender', self.shot, self.spec, 'OPTIX')

    @patch('bvl.render.subprocess.run')
    def test_keyframes_are_a_subset_with_global_progress(self, run):
        def draw(args, **kwargs):
            self.assertEqual(args[args.index('-f') + 1], '1,3')
            for i in (1, 3):
                (self.frames / f'frame_{i:04d}.png').write_bytes(png())

        run.side_effect = draw
        events = []
        render('blender', self.shot, self.spec, 'CPU', lambda *e: events.append(e),
               numbers=[3, 1, 3])
        self.assertEqual(events, [(0, 3), (2, 3)])
        self.assertEqual(missing(self.shot, self.spec), [2])
        render('blender', self.shot, self.spec, 'CPU', numbers=[1])
        self.assertEqual(run.call_count, 1)

    @patch('bvl.render.subprocess.run')
    def test_invalid_keyframes_fail_before_creating_state(self, run):
        for invalid in ([], [0], [-1], [1, 4], [True], [3.0], ['-P'], '1'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                render('blender', self.shot, self.spec, 'CPU', numbers=invalid)
        self.assertFalse(self.frames.exists())
        run.assert_not_called()

    @patch('bvl.render.subprocess.run')
    def test_exit_zero_without_output_is_failure(self, run):
        with self.assertRaises(RuntimeError):
            render('blender', self.shot, self.spec, 'CPU')
        self.assertEqual(run.call_count, 1)

    @patch('bvl.render.subprocess.run')
    def test_retry_must_not_overwrite_a_linked_file(self, run):
        with self.assertRaises(RuntimeError):
            render('blender', self.shot, self.spec, 'CPU')
        run.reset_mock()
        try:
            os.link(self.scene, self.frames / 'frame_0001.png')
        except OSError as exc:
            self.skipTest(str(exc))
        with self.assertRaises(ValueError):
            render('blender', self.shot, self.spec, 'CPU')
        self.assertEqual(self.scene.read_bytes(), b'scene')
        run.assert_not_called()

    @patch('bvl.render.subprocess.run')
    def test_untrusted_frames_and_links_rejected_before_launch(self, run):
        self.frames.mkdir()
        file = self.frames / 'frame_0002.png'
        file.write_bytes(png())
        with self.assertRaises(ValueError):
            render('blender', self.shot, self.spec, 'CPU')
        file.unlink()
        try:
            file.symlink_to(self.scene)
        except OSError as exc:
            self.skipTest(str(exc))
        with self.assertRaises(ValueError):
            missing(self.shot, self.spec)
        file.unlink()
        self.frames.rmdir()
        self.frames.symlink_to(self.shot, target_is_directory=True)
        with self.assertRaises(ValueError):
            render('blender', self.shot, self.spec, 'CPU')
        run.assert_not_called()
