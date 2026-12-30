"""Synthetic A/B frames only. No Blender, network or prior renders."""
import json
import math
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
import zlib

from bvl.flight_measure import measure


def _chunk(name, data):
    return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))


def _frame(path, angle, kind='scene', width=192, height=108):
    # Rasterize a few hard edges in world coordinates, rotating the image clockwise.
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    scan = bytearray()
    for j in range(height):
        scan.append(0)
        for i in range(width):
            x, y = i - (width - 1) / 2, j - (height - 1) / 2
            u, v = x * c + y * s, y * c - x * s
            if kind == 'flat':
                value = 120
            elif kind == 'faint':
                value = 120 + int(v > 0)
            elif kind == 'symmetric':
                value = 200 if u * v > 0 else 40
            else:
                value = 220 if v < -7 else 80
                if (-37 < u < -13 and -25 < v < 11) or (11 < u < 39 and v > 6):
                    value = 20
            scan.append(value)
    head = struct.pack('>IIBBBBB', width, height, 8, 0, 0, 0, 0)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', head)
                     + _chunk(b'IDAT', zlib.compress(scan)) + _chunk(b'IEND', b''))


class FlightMeasureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def frame(self, index, angle, **kw):
        _frame(self.folder / f'frame_{index:04d}.png', angle, **kw)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'needs local ffmpeg')
    def test_signed_angles_without_target_leakage(self):
        for i, angle in enumerate([3, 10, 0, 18.3, -15, 0], 1):
            self.frame(i, angle)
        report = measure(self.folder, [15.3, -25, 0])
        self.assertEqual(report['status'], 'matched', report)
        self.assertLess(report['max_error_deg'], 0.5)
        wrong = measure(self.folder, [-12, 2, 7])
        self.assertEqual(wrong['status'], 'review')
        self.assertGreater(wrong['max_error_deg'], 26)
        for a, b in zip(report['frames'], wrong['frames']):
            self.assertEqual(a['measured_deg'], b['measured_deg'])
        json.dumps(wrong, allow_nan=False)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'needs local ffmpeg')
    def test_uninformative_and_ambiguous_pairs(self):
        for i, kind in enumerate(['flat', 'faint', 'symmetric', 'scene'] * 2, 1):
            self.frame(i, 0, kind=kind)
        report = measure(self.folder, [0] * 4)
        self.assertEqual(report['status'], 'unverified')
        self.assertIsNone(report['max_error_deg'])
        self.assertEqual([r['reason'] for r in report['frames'][:3]],
                         ['low_contrast', 'low_contrast', 'ambiguous'])
        self.assertEqual(report['frames'][-1]['status'], 'matched')

    def test_gaps_extra_and_mismatched_frames(self):
        self.frame(1, 0)
        self.frame(3, 0)
        self.assertEqual(measure(self.folder, [0])['status'], 'unverified')
        self.frame(2, 0)
        self.assertEqual(measure(self.folder, [0])['status'], 'unverified')
        self.frame(4, 0, width=160, height=90)
        self.assertEqual(measure(self.folder, [0, 0])['status'], 'unverified')

    def test_invalid_series_and_png(self):
        for bad in ([], [float('nan')], [26], [True]):
            self.assertEqual(measure(self.folder, bad)['reason'], 'invalid_expected')
        self.frame(1, 0)
        (self.folder / 'frame_0002.png').write_bytes(b'bad')
        self.assertEqual(measure(self.folder, [0])['reason'], 'invalid_png')
