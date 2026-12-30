"""Real, short FFmpeg round-trips for the edit boundary."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import wave

from bvl.edit import compose, verify


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg not installed')
class EditTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.run_dir = Path(area.name) / "短片 A"
        self.project = {
            'render': {'width': 64, 'height': 48, 'fps': 24, 'samples': 3},
            'shots': [{'id': 'z', 'frames': 3}, {'id': 'a', 'frames': 4}],
        }
        for shot, color in zip(self.project['shots'], ['red', 'blue']):
            folder = self.run_dir / 'shots' / shot['id'] / 'frames'
            folder.mkdir(parents=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'color=c=' + color + ':s=64x48', '-frames:v', '5',
                            str(folder / 'frame_%04d.png')], check=True)

    def test_cut_in_list_order_and_only_requested_frames(self):
        film = compose(self.run_dir, self.project)
        self.assertEqual(film, self.run_dir / 'film.mp4')
        report = verify(film, self.project)
        json.dumps(report)
        self.assertEqual(report['frames'], 7)
        self.assertAlmostEqual(report['duration'], 7/24, places=4)
        self.assertFalse(report['audio'] or report['subtitles'])
        rgb = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(film),
                                       '-vf', 'scale=1:1', '-f', 'rawvideo',
                                       '-pix_fmt', 'rgb24', '-'])
        self.assertEqual([r > b for r, b in zip(rgb[::3], rgb[2::3])], [True]*3 + [False]*4)
        original = film.read_bytes()
        with self.assertRaises(FileExistsError):
            compose(self.run_dir, self.project)
        self.assertEqual(film.read_bytes(), original)
        self.project['shots'][0]['frames'] = 5
        with self.assertRaises(ValueError):
            verify(film, self.project)

    def test_audio_fit_and_timed_caption(self):
        self.project['audio'] = 'voice.wav'
        self.project['shots'][1]['subtitle'] = '第二镜'
        for samples in (800, 8000):
            with self.subTest(samples=samples):
                with wave.open(str(self.run_dir / 'voice.wav'), 'wb') as track:
                    track.setparams((1, 2, 8000, 0, 'NONE', ''))
                    track.writeframes(b'\x08\x08' * samples)
                film = compose(self.run_dir, self.project)
                info = verify(film, self.project)
                self.assertTrue(info['audio'] and info['subtitles'])
                srt = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(film),
                                               '-map', '0:s:0', '-f', 'srt', '-'], text=True)
                self.assertIn('00:00:00,125 --> 00:00:00,292', srt)
                self.assertIn('第二镜', srt)
                film.unlink()

    def test_caption_roundtrip_and_reject_changed_caption(self):
        self.project['shots'][0]['subtitle'] = 'A & B'
        self.project['shots'][1]['subtitle'] = '夜幕'
        film = compose(self.run_dir, self.project)
        srt = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(film),
                                       '-map', '0:s:0', '-f', 'srt', '-'], text=True)
        self.assertIn('A & B', srt)
        self.assertIn('夜幕', srt)
        self.project['shots'][1]['subtitle'] = '日出'
        with self.assertRaises(ValueError):
            verify(film, self.project)

    def test_failure_does_not_publish_and_can_retry(self):
        frame = self.run_dir / 'shots/z/frames/frame_0002.png'
        data = frame.read_bytes()
        frame.write_bytes(b'not a PNG')
        with self.assertRaises((subprocess.CalledProcessError, ValueError)):
            compose(self.run_dir, self.project)
        self.assertFalse((self.run_dir / 'film.mp4').exists())
        frame.write_bytes(data)
        self.assertTrue(compose(self.run_dir, self.project).is_file())

    def test_audio_must_be_local(self):
        link = self.run_dir / 'voice.wav'
        external = self.run_dir.parent / 'other.wav'
        external.touch()
        link.symlink_to(external)
        for path in ('../other.wav', 'voice.wav', str(external), 'https://example.net/voice.wav'):
            self.project['audio'] = path
            with self.subTest(path=path), self.assertRaises(ValueError):
                compose(self.run_dir, self.project)
