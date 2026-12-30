import io
import json
import unittest
from copy import deepcopy

from bvl import clearance


PLAN = {
    "frames": [1, 3],
    "checks": [
        {"id": "feet", "kind": "contact", "moving": ["Left", "Right"],
         "against": ["Floor"], "tolerance_m": .001},
        {"id": "door", "kind": "clearance", "moving": ["Cab"],
         "against": ["Arch"], "minimum_m": .1, "surface": True, "frames": [2, 2]}
    ]
}


def entries():
    for f in range(1, 4):
        yield [f, "feet", [[0, 'Floor', False], [.0007, 'Floor', False]]]
        if f == 2:
            yield [f, "door", [[.1, 'Arch', False]]]


def report(rows):
    return clearance.summarize(PLAN, io.StringIO(''.join(json.dumps(r)+'\n' for r in rows)))


class ClearanceTests(unittest.TestCase):
    def test_valid_intervals_and_worst_object(self):
        clearance.validate(PLAN)
        result = report(entries())
        self.assertTrue(result['passed'])
        self.assertEqual(result['checks']['feet']['samples'], 6)
        self.assertEqual(result['checks']['feet']['worst']['object'], 'Right')
        self.assertEqual(result['checks']['door']['samples'], 1)

    def test_gap_penetration_no_support_and_surface_collision_block(self):
        for gap in (None, -.004, .009):
            rows = list(entries())
            rows[1][2][0] = [gap, 'Floor' if gap is not None else None, False]
            rows[2][2][0] = [0, 'Arch', True]
            result = report(rows)
            self.assertFalse(result['passed'])
            self.assertEqual(result['checks']['feet']['worst']['frame'], 2)
            self.assertEqual(result['checks']['door']['intersections'], 1)
            self.assertEqual(result['checks']['feet']['failed_frames'], 1)

    def test_incomplete_or_invalid_evidence_never_passes(self):
        valid = list(entries())
        for bad in (valid[1:], valid[:-1], valid + valid[:1], valid[:1]*4):
            with self.assertRaises(ValueError):
                report(bad)
        for bad in ([.1, 'Else', False], [float('nan'), 'Floor', False],
                    [True, 'Floor', False], [0, 'Floor', True]):
            rows = list(entries())
            rows[0][2][0] = bad
            with self.assertRaises(ValueError):
                report(rows)

    def test_plan_validation(self):
        for change in (dict(tolerance_m=-1), dict(tolerance_m=float('inf')),
                       dict(moving=['Left', 'Left']), dict(against=['Left']),
                       dict(frames=[1, 4]), dict(frames=[2, 1]), dict(frames=[False, 1]),
                       dict(id="door"), dict(unknown=1), dict(surface=True),
                       dict(kind='other'), dict(against=[])):
            plan = deepcopy(PLAN)
            plan['checks'][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                clearance.validate(plan)
