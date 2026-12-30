import base64
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from bvl.storyboard import storyboard


def image(color):
    def chunk(kind, data):
        return (struct.pack('>I', len(data)) + kind + data
                + struct.pack('>I', zlib.crc32(kind + data)))
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', 32, 16, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress((b'\0' + color * 32) * 16))
            + chunk(b'IEND', b''))


class StoryboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name)
        self.project = {
            'title': '月光 <script>alert(1)</script>', 'version': 7, 'id': 'moon',
            'script': '起风了。',
            'render': {'width': 32, 'height': 16, 'fps': 12, 'samples': 2},
            'shots': [
                {'id': 'wide', 'frames': 13, 'scene': 'orrery', 'description': '靠近月球'},
                {'id': 'head', 'frames': 2, 'scene': 'wheel', 'subtitle': '亮起来了。'},
            ],
        }

    def test_text_then_middle_then_three_frames(self):
        target = storyboard(self.run_dir, self.project)
        self.assertEqual(target, self.run_dir / 'storyboard.html')
        text = target.read_text(encoding='utf-8')
        self.assertNotIn('<script>', text)
        self.assertIn('&lt;script&gt;', text)
        self.assertLess(text.index('靠近月球'), text.index('亮起来了。'))
        self.assertIn('起风了。', text)
        self.assertIn('00:00:01:01', text)
        self.assertNotIn('<img ', text)
        folder = self.run_dir / 'shots/wide/frames'
        folder.mkdir(parents=True)
        frame = image(b'\xff\0\0')
        (folder / 'frame_0007.png').write_bytes(frame)
        page = storyboard(self.run_dir, self.project).read_text(encoding='utf-8')
        self.assertIn('data:image/png;base64,' + base64.b64encode(frame).decode('ascii'), page)
        self.assertEqual(page.count('<img '), 1)
        (folder / 'frame_0001.png').write_bytes(image(b'\0\xff\0'))
        (folder / 'frame_0013.png').write_bytes(image(b'\0\0\xff'))
        page = storyboard(self.run_dir, self.project).read_text(encoding='utf-8')
        self.assertEqual(page.count('<img '), 3)
        self.assertLess(page.index('0001'), page.index('0007'))

    def test_expanded_sheet_prefers_valid_finals_per_frame_and_marks_gaps(self):
        final = self.run_dir/'shots/wide/frames'
        proof = self.run_dir/'proofs/CPU/wide/frames'
        final.mkdir(parents=True)
        proof.mkdir(parents=True)
        live, obsolete = image(b'ABC'), image(b'XYZ')
        (final/'frame_0001.png').write_bytes(live)
        (proof/'frame_0001.png').write_bytes(obsolete)
        (final/'frame_0007.png').write_bytes(b'broken')
        (proof/'frame_0007.png').write_bytes(image(b'DEF'))
        (proof/'frame_0004.png').write_bytes(image(b'GHI'))
        self.project['shots'][1]['frames'] = 1
        page = storyboard(self.run_dir, self.project, {'wide': [4, 4, 1]}).read_text()
        self.assertIn(base64.b64encode(live).decode(), page)
        self.assertNotIn(base64.b64encode(obsolete).decode(), page)
        self.assertEqual(page.count('<img '), 3)
        self.assertIn('正式帧', page)
        self.assertIn('事件帧', page)
        self.assertEqual(page.count('试帧 · CPU<span>'), 2)
        self.assertEqual(page.count('缺帧'), 2)
        self.assertEqual(page.count('F0001'), 2)
        self.assertEqual(page.count('F0004'), 1)
        self.assertLess(page.index('F0004'), page.index('F0007'))
        self.assertLess(page.index('F0007'), page.index('F0013'))
        self.assertNotIn('<script>', page)

    def test_invalid_event_sheet_does_not_replace_existing_page(self):
        target = storyboard(self.run_dir, self.project)
        before = target.read_bytes()
        for events in ({'bad': []}, {'head': [3]}, {'wide': '7'}):
            with self.subTest(events=events), self.assertRaises(ValueError):
                storyboard(self.run_dir, self.project, events)
        self.assertEqual(target.read_bytes(), before)

    def test_reject_links_and_escaping_ids(self):
        outside = self.run_dir / 'outside'
        outside.mkdir()
        (self.run_dir / 'shots').symlink_to(outside)
        with self.assertRaises(ValueError):
            storyboard(self.run_dir, self.project)
        (self.run_dir / 'shots').unlink()
        self.project['shots'][0]['id'] = '../outside'
        with self.assertRaises(ValueError):
            storyboard(self.run_dir, self.project)
        self.assertFalse((self.run_dir / 'storyboard.html').exists())
