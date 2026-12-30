"""Candidate tests use metadata fixtures and in-memory pixels only."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bvl import candidate


def sample(frames=4, rate=24):
    return dict(width=768, height=432, frames=frames, fps=rate, duration=frames/rate,
                sha256='a'*64, audio=False, subtitles=False, codec='h264', pix_fmt='yuv420p',
                cfr=True, color={'color_range':'tv','color_primaries':'bt709',
                                 'color_space':'unknown','color_transfer':'iec61966-2-1'})


class CandidateTests(unittest.TestCase):
    def compare(self, media=None, source=None, first=1, last=4, strict=True):
        src = source or sample()
        other = media or sample()
        with patch('bvl.candidate._local', side_effect=Path), \
                patch('bvl.candidate._measure', side_effect=[(src,[]),(other,[])]), \
                patch('bvl.candidate.digest',return_value='a'*64), \
                patch('bvl.candidate._compare',return_value={'identical_pixels':True,'source':{'cuts':[]},
                        'candidate':{'cuts':[],'black':[],'duplicates':[],'flicker':[]}}):
            return candidate.inspect(Path('test.mp4'),Path('source.mp4'),first,last,strict=strict)

    def test_interval_is_inclusive_and_audio_is_never_adopted(self):
        report = self.compare(source=dict(sample(10),audio=True), first=5, last=8)
        self.assertTrue(report['passed'])
        self.assertTrue(report['warnings'])
        self.assertTrue(report['comparison']['identical_pixels'])
        mismatch = self.compare(source=sample(10), first=5, last=9)
        self.assertFalse(mismatch['passed'])
        self.assertIn('1 帧',' '.join(mismatch['errors']))
        self.assertFalse(mismatch['comparison'])
        extra = self.compare(sample(5))
        self.assertIn('多 1 帧',' '.join(extra['errors']))

    def test_reject_drift(self):
        for values in [dict(width=960), dict(height=480),dict(cfr=False),
                       dict(fps=25),dict(duration=.2),dict(pix_fmt='yuv420p10le')]:
            with self.subTest(change=values):
                self.assertFalse(self.compare(dict(sample(),**values))['passed'])
        color = dict(sample()['color'],color_space='bt709')
        self.assertFalse(self.compare(dict(sample(),color=color))['passed'])
        self.assertTrue(self.compare(dict(sample(),color=color),strict=False)['warnings'])
        self.assertFalse(self.compare(sample(5),strict=False)['passed'])

    def test_bad_intervals(self):
        for a,b in [(0,1),(4,2),(True,2),(2,False),(1,5)]:
            with self.assertRaises(ValueError):
                self.compare(first=a,last=b)

    def test_pts_and_shape(self):
        def frame(pts, **kw):
            return dict(pts=pts,duration=512,width=768,height=432,pix_fmt='yuv420p',**kw)
        m=sample()
        ok=[frame(0),frame(512),frame(1024),frame(1536)]
        self.assertEqual(candidate._timing(iter(ok),m,'1/12288'), (4,True,True))
        for n in (0,1,2,3):
            bad=list(ok)
            bad[n] = frame(512*n+8)
            self.assertEqual(candidate._timing(iter(bad),m,'1/12288'),(4,False,True))
        bad=list(ok)
        bad[1]=dict(ok[1],width=720)
        self.assertEqual(candidate._timing(iter(bad),m,'1/12288'),(4,True,False))

    def test_proxy_not_a_pixel_identity_claim(self):
        def frames(values):
            return iter(bytes([v])*8 for v in values)
        report=candidate._stats(frames([140,140,140,11,11]),frames([140,0,140,140,11]),first=10,last=14)
        self.assertIn(4,report['source']['cuts'])
        self.assertEqual(report['candidate']['black'],[[2,2]])
        self.assertEqual(report['candidate']['flicker'],[2])
        self.assertEqual(report['source']['duplicates'],[[2,3],[5,5]])
        self.assertEqual(report['peak_frame'],2)
        self.assertNotIn('identical_pixels',report)
        with self.assertRaises(ValueError):
            candidate._stats(frames([1,2]),frames([1]),first=1,last=2)

    def test_paths_are_plain_local_mp4(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for item in ['https://fake.invalid/video.mp4', '../clip.mp4','file:/unsafe.mp4',
                         'folder/data.m3u8',d, root/'missing.mp4']:
                with self.assertRaises(ValueError):
                    candidate._local(item)
            p=root/'playlist.m3u8'
            p.write_text('#EXTM3U')
            link=root/'link.mp4'
            link.symlink_to(p)
            with self.assertRaises(ValueError):
                candidate._local(link)
            link.unlink()
            ring=root/'nested'
            ring.symlink_to(root,target_is_directory=True)
            with self.assertRaises(ValueError):
                candidate._local(ring/'missing.mp4')

    def test_probe_checks_rate_and_file_integrity(self):
        with patch('bvl.candidate._local',return_value=Path('stub.mp4')), \
                patch('bvl.candidate._measure',return_value=(sample(),[])), \
                patch('bvl.candidate.digest',return_value='a'*64):
            self.assertEqual(candidate.probe('stub.mp4'),sample())
            with patch('bvl.candidate._measure',return_value=(dict(sample(),cfr=False),[])):
                with self.assertRaises(ValueError):
                    candidate.probe('stub.mp4')
