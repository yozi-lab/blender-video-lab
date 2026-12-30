from collections import Counter
from math import isfinite
from unittest import TestCase

from examples.alpine.viaduct import Bridge, pieces


class ArchTest(TestCase):
    def test_invalid_or_degenerate_geometry(self):
        for change in [dict(radius=5.2), dict(radius=-1), dict(width=0), dict(spans=1.2),
                       dict(span=float('nan')),dict(skew=float('inf')),dict(crown=-.4)]:
            with self.assertRaises(ValueError):
                Bridge(**change)

    def test_shared_supports_and_arch_clearance(self):
        b = Bridge()
        self.assertGreaterEqual(sum(50 < b.center(i) < 100 for i in range(b.spans)),5)
        self.assertLess(b.crown, b.top)
        self.assertAlmostEqual(b.opening(b.crown),0)
        self.assertAlmostEqual(b.opening(b.spring),b.radius)
        self.assertAlmostEqual(b.crown-b.spring,b.radius)
        self.assertLess(b.radius*2, b.span)
        self.assertAlmostEqual(b.center(2)-b.center(1),b.span)

    def test_all_blocks_closed_repeatable_and_below_deck(self):
        b = Bridge(spans=2)
        blocks = list(pieces(b))
        self.assertEqual(blocks,list(pieces(b)))
        kinds = Counter(k for k,pts in blocks)
        self.assertEqual(kinds['pier'],3)
        self.assertGreater(kinds['ring'],32)
        self.assertGreater(kinds['face'],100)
        for kind, pts in blocks:
            self.assertEqual(len(set(pts)),8)
            self.assertTrue(all(isfinite(c) for p in pts for c in p))
            self.assertLessEqual(max(z for x,y,z in pts), b.top + .001)
            self.assertGreater(max(y for x,y,z in pts)-min(y for x,y,z in pts),.01)

    def test_top_ledge_does_not_rise_with_lower_arch_belt(self):
        b = Bridge()
        self.assertEqual(b.lift('Ledge', -.068), 0)
        self.assertAlmostEqual(b.lift('Ledge', -1.304), .93)
        self.assertEqual(b.lift('Ice on spring ledge',-1.434),b.lift('Icicles',-1.715))
        self.assertEqual(b.lift('Rail',0),0)

    def test_camera_envelope_limits_only_oversized_flakes(self):
        from examples.alpine.viaduct import flake_factor
        self.assertEqual(flake_factor(.001,2,40),1)
        self.assertLess(flake_factor(.01,.25,40),.25)
        self.assertGreater(flake_factor(.01,.25,40),0)
