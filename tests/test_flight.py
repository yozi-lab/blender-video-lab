from pathlib import Path
import unittest

from bvl.flight import track
from bvl.storage import read_json


class Flight(unittest.TestCase):
    def setUp(self):
        self.p = read_json(Path(__file__).parents[1]/'examples/flight/north.json')

    def test_path(self):
        t = track(self.p)
        self.assertEqual(len(t), 84)
        self.assertEqual(t[0]['offset'], [0, 0, 0])
        self.assertEqual(t[-1]['offset'], [23.3, -132, -38])
        self.assertTrue(all(a['offset'][1] > b['offset'][1] for a,b in zip(t,t[1:])))
        a = [row['bank'] for row in t]
        self.assertEqual(a[0], 0)
        self.assertGreater(max(a), 8)
        self.assertLess(min(a), -8)
        self.assertLess(max(map(abs,a)), 25)
        self.assertEqual(t, track(self.p))

    def test_single_variable(self):
        a, b = track(self.p), track(dict(self.p, bank_fraction=0))
        for x,y in zip(a,b):
            self.assertEqual(dict(x, bank=0), y)

    def test_invalid(self):
        for key, value in [('study','../x'), ('frames',1),('width',650),('samples',False),
                           ('left_m',float('nan')), ('forward_m',[0,0]),('bank_fraction',1.2),
                           ('start',0),('obstacles',[]), ('extra',False)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                track(dict(self.p, **{key:value}))
