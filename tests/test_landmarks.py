"""Offline tests for projected edge positions, using tiny synthetic PNGs."""
import shutil
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from bvl import landmarks


def anchor(**changes):
    item = dict(id='cab', axis='x', ref=[0, 0, 1, 1], sample=[0, 0, 1, 1],
                edge='rise', tolerance=.02)
    return {**item, **changes}


def png(path, w, h, pixel):
    def chunk(key, value):
        return struct.pack('>I', len(value)) + key + value + struct.pack('>I', zlib.crc32(key + value))
    header = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
    rows = b''.join(b'\0' + b''.join(bytes([pixel(x, y)]) * 3 for x in range(w)) for y in range(h))
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) +
                     chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


class Schema(unittest.TestCase):
    def test_invalid_anchors(self):
        items = [None, [], {}, [None], [{}], [anchor(), anchor()], [anchor(x=2)]]
        for field, values in (
                ('id', [None, '', 'bad id', 'a/b', 'a'*49]),
                ('axis', ['X', [], 1]), ('edge', ['left', {}]),
                ('tolerance', [False, -1, 1.2, float('nan'), '0.1']),
                ('ref', [None, [0, 1, 1], [0, .3, 1, .3], [0, 1, 1, 0]]),
                ('sample', [[True, 0, 1, 1], [0, 0, 2, 1], [0, 0, 0, .2], [-.1, 0, .4, .8]])):
            items.extend([anchor(**{field: v})] for v in values)
        for bad in items:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                landmarks.validate(bad)


@unittest.skipUnless(shutil.which('ffmpeg'), '需要 FFmpeg 解码 PNG')
class Edges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ref = Path(tmp.name) / 'reference.png'
        self.sample = Path(tmp.name) / '试帧 100%.png'
        png(self.ref, 100, 50, lambda x, y: 100 * (x >= 25) + 120 * (y < 30))

    def test_independent_boxes_resolution_direction_and_inclusive_threshold(self):
        png(self.sample, 200, 100, lambda x, y: 90 * (x >= 90) + 130 * (y < 50))
        horizontal, vertical = landmarks.measure(self.ref, self.sample, [
            anchor(ref=[.1, 0, .4, .2], sample=[.4, .5, .6, .8]),
            anchor(id='arch', axis='y', edge='fall', tolerance=.1)])
        self.assertEqual((horizontal['id'], horizontal['axis'], horizontal['status']), ('cab', 'x', 'drift'))
        self.assertEqual((horizontal['reference'], horizontal['actual']), (.25, .45))
        self.assertAlmostEqual(horizontal['delta'], .2)
        self.assertEqual(vertical['status'], 'ok')
        self.assertAlmostEqual(vertical['delta'], -.1)
        self.assertEqual(vertical['tolerance'], .1)

    def test_multiple_equal_edges_weak_wrong_direction_and_small_boxes(self):
        png(self.sample, 100, 50, lambda x, y: 100 * (20 <= x < 70) + 3 * (y < 25))
        rows = landmarks.measure(self.ref, self.sample, [
            anchor(edge='either'), anchor(id='weak', axis='y', edge='fall'),
            anchor(id='wrong', edge='fall'), anchor(id='small', sample=[.19, 0, .21, 1]),
            anchor(id='plain', sample=[.25, 0, .55, 1]), anchor(id='single', edge='rise')])
        self.assertTrue(all(r['status'] == 'uncertain' and r['delta'] is None for r in rows[:-1]))
        self.assertIsNone(rows[2]['reference'])
        self.assertAlmostEqual(rows[-1]['delta'], -.05)

    def test_identical_edges_different_resolutions(self):
        png(self.sample, 80, 40, lambda x, y: 140 * (x >= 20))
        row, = landmarks.measure(self.ref, self.sample, [anchor(edge='either', tolerance=0)])
        self.assertEqual((row['status'], row['delta']), ('ok', 0))

    def test_incompatible_or_invalid_image(self):
        png(self.sample, 100, 51, lambda x, y: x)
        for contents in (self.sample.read_bytes(), b'bad', self.ref.read_bytes()[:-3]):
            self.sample.write_bytes(contents)
            with self.assertRaises(ValueError):
                landmarks.measure(self.ref, self.sample, [anchor()])
