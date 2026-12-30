"""Exercise PCM timing and clipping with deterministic test bytes, no personal audio."""
import struct
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import wave

from bvl import dubbing
from bvl.storage import digest


def clip(shot, start, end, first=1):
    return {'shot': shot, 'in': start, 'out': end, 'first': first, 'last': first + end - start}


class DubbingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.run = self.root/'run'
        self.run.mkdir()
        self.output = self.root/'mix.wav'
        self.project = {'render': {'fps': 24}, 'shots': [{'id':'a', 'frames':96}, {'id':'b','frames':120}]}
        self.clips = [clip('a', 1, 96), clip('b', 1, 120, 97)]

    def mix(self, cues=()):
        return dubbing.mix(self.run, self.project, self.clips, list(cues), self.root, self.output)

    def test_sample_boundaries_and_reordered_edit(self):
        self.assertEqual(dubbing.sample(102, 24), 204000)
        self.assertEqual(dubbing.sample(20, 16), 60000)
        self.assertEqual(dubbing.sample(29, 29), 48000)
        self.assertNotEqual(29 * dubbing.sample(1, 29), 48000)
        spans = dubbing.spans(self.project, [clip('b',7,8),clip('a',1,1,3)])
        self.assertEqual(spans, [(204000,4000),(0,2000)])

    def test_no_audio_no_output(self):
        with patch('subprocess.run', side_effect=AssertionError):
            result = self.mix()
        self.assertFalse(result['audio'])
        self.assertFalse(self.output.exists())

    def test_invalid_timing_paths_and_window_overlap(self):
        cue = {'start':12, 'end':36, 'file':'voice.wav'}
        with patch('subprocess.run', side_effect=AssertionError):
            for changes in [dict(start=0), dict(start=True), dict(end=11), dict(end=217),
                            dict(file='../voice.wav'), dict(file='a://b.mp3'), dict(file='a.mp4'),
                            dict(gain_db=float('nan')), dict(duck_db=1), dict(stretch=True)]:
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    self.mix([dict(cue, **changes)])
            with self.assertRaisesRegex(ValueError, '重叠'):
                self.mix([cue,dict(cue,start=36,end=38)])
            for broken in [[],[clip('a',1,97)],[clip('x',1,2)],[clip('a',1,2,2)],
                           [dict(clip('a',1,3),last=4)]]:
                self.clips = broken
                with self.assertRaises(ValueError):
                    self.mix()
        self.assertFalse(self.output.exists())

    def test_no_links_overwrite_or_writes_inside_original(self):
        outside = self.root/'original.wav'
        outside.write_bytes(b'not audio')
        (self.root/'link.wav').symlink_to(outside)
        (self.root/'parent').symlink_to(self.run, target_is_directory=True)
        cue = {'start':1,'end':2}
        for name in ('link.wav', 'parent/w.wav'):
            with self.assertRaises(ValueError):
                self.mix([dict(cue, file=name)])
        self.output = outside
        with self.assertRaises(FileExistsError):
            self.mix()
        self.assertEqual(outside.read_bytes(), b'not audio')
        self.output = self.run/'should-not-write.wav'
        with self.assertRaises(ValueError):
            self.mix()

    def test_duck_ramp(self):
        gain = dubbing.envelope(12000, 24000, .25)
        self.assertEqual(gain(0), 1)
        self.assertGreater(gain(11999), .25)
        self.assertEqual(gain(12000), .25)
        self.assertEqual(gain(23999), .25)
        self.assertLess(gain(24001), 1)
        self.assertEqual(gain(48000), 1)


@unittest.skipUnless(shutil.which('ffmpeg'), 'needs FFmpeg')
class PCMFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.run = self.root/'original'
        self.run.mkdir()
        self.output = self.root/'mix.wav'
        self.project = {'render': {'fps':24}, 'shots':[{'id':'a','frames':96},{'id':'b','frames':120}],
                        'audio':'bed.wav'}
        self.clips = [clip('b',7,30),clip('a',1,24,25)]
        # Vary each PCM block to detect moved / repeated samples. Peaks deliberately
        # exceed the clipping threshold at +24 dB. This fixture stays in the temp dir.
        bed = self.run/'bed.wav'
        with wave.open(str(bed),'wb') as dst:
            dst.setparams((2,2,48000,0,'NONE',''))
            dst.writeframes(b''.join(struct.pack('<hh', 4800+i, -4200-i)*480 for i in range(900)))
        with wave.open(str(bed),'rb') as src, wave.open(str(self.root/'read.wav'),'wb') as dst:
            dst.setparams(src.getparams())
            dst.writeframes(src.readframes(24000))

    def mix(self,cues):
        return dubbing.mix(self.run, self.project, self.clips, cues, self.root,self.output)

    def test_bed_exact_cut_and_reorder(self):
        before = digest(self.run/'bed.wav')
        result = self.mix([])
        self.assertEqual((result['samples'],result['duration']),(96000,2))
        with wave.open(str(self.run/'bed.wav'),'rb') as source, wave.open(str(self.output),'rb') as output:
            source.setpos(204000)
            self.assertEqual(output.readframes(48000),source.readframes(48000))
            source.rewind()
            self.assertEqual(output.readframes(48000),source.readframes(48000))
        self.assertEqual(digest(self.run/'bed.wav'),before)

    def test_voice_does_not_slide_or_truncate(self):
        cue = {'start':25,'end':36,'file':'read.wav'}
        with self.assertRaisesRegex(ValueError,'超'):
            self.mix([dict(cue,end=35)])
        self.assertFalse(self.output.exists())
        with self.assertRaisesRegex(ValueError,'峰值|削波'):
            self.mix([dict(cue,gain_db=24)])
        self.assertFalse(self.output.exists())
        result=self.mix([cue])
        self.assertEqual(result['cues'][0]['start_sample'],48000)
        self.assertEqual(result['cues'][0]['samples'],24000)
        self.assertEqual(result['sha256'],digest(self.output))
        self.assertLess(result['peak_db'],0)
        self.assertIsNotNone(result['rms_db'])
        with wave.open(str(self.output),'rb') as output:
            self.assertEqual((output.getnchannels(),output.getframerate(),output.getnframes()), (2,48000,96000))

    def test_no_bed_and_trailing_silence(self):
        del self.project['audio']
        result=self.mix([dict(file='read.wav',start=2,end=24)])
        self.assertTrue(result['audio'])
        with wave.open(str(self.output),'rb') as output, wave.open(str(self.root/'read.wav'),'rb') as source:
            self.assertFalse(any(output.readframes(2000)))
            self.assertEqual(output.readframes(24000),source.readframes(24000))
            self.assertFalse(any(output.readframes(70000)))

    def test_long_bed_must_not_be_silently_trimmed(self):
        self.project['shots'][-1]['frames'] = 119
        with self.assertRaisesRegex(ValueError,'底声'):
            self.mix([])
        self.assertFalse(self.output.exists())
