"""Offline contract tests. The Blender smoke path lives in docs/parts.md."""
import argparse
import copy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bvl import parts
from bvl.storage import read_json, write_json


EXAMPLE = Path(__file__).resolve().parents[1]/'examples/parts/marker.json'


class PartsTests(TestCase):
    def setUp(self):
        self.spec = read_json(EXAMPLE)
        self.items = self.spec['parts']

    def test_metric_positions_and_subtree(self):
        plan = parts.plan(self.spec)
        self.assertEqual(set(plan), {item['id'] for item in self.items})
        self.assertEqual(plan['foot']['size'], [.4,.4,.1])
        self.assertAlmostEqual(plan['snow']['world'][2], .863)
        self.assertAlmostEqual(plan['snow']['gap_m'], 0)
        self.assertEqual(plan['cap']['parent'], 'seal')
        self.assertEqual(list(parts.select(plan, 'cap')), ['cap','snow'])
        self.assertRaises(ValueError, parts.select, plan, 'absent')
        self.assertEqual(set(parts.PRESETS), {p['material'] for p in self.items})

    def test_input_rejections(self):
        for index, changes in [
                (0,dict(extra=1)), (0,dict(id='../a')), (0,dict(size=[1,1,0])),
                (0,dict(center=[0,0,float('inf')])), (0,dict(size=[1,1,True])),
                (0,dict(bevel=51)), (1,dict(id='foot')), (1,dict(parent='plate')),
                (1,dict(parent='cap')), (1,dict(gap=[1,0])), (1,dict(face='z')),
                (1,dict(center=[350,0,70])), (1,dict(material='script.py')),
                (2,dict(size=[30,24,15])), (2,dict(shape='cone')),
                (3,dict(center=[-86,-86,27.5])), (-1,dict(center=[130,130,30]))]:
            with self.subTest(index=index,changes=changes):
                spec = copy.deepcopy(self.spec)
                spec['parts'][index].update(changes)
                self.assertRaises(ValueError,parts.plan,spec)
        for spec in (dict(self.spec, units='inch'),dict(self.spec,parts=[])):
            self.assertRaises(ValueError,parts.plan,spec)

    def test_gaps_are_design_specific(self):
        self.items[-1]['center'][2] += 1.5
        self.assertRaisesRegex(ValueError, 'snow', parts.plan, self.spec)
        self.items[-1]['gap'] = [1,2]
        self.assertAlmostEqual(parts.plan(self.spec)['snow']['gap_m'], .0015)
        self.items[-1]['center'][2] = 29
        self.assertRaises(ValueError, parts.plan, self.spec)

    def test_side_attachment_and_units(self):
        for scale, units in [(1,'m'),(.01,'cm'),(.001,'mm')]:
            spec=dict(units=units,parts=[
                dict(id='a',shape='box',material='steel',size=[1,2,3],center=[0,0,0]),
                dict(id='b',shape='box',material='steel',size=[1,1,1],center=[-1,0,0],
                     parent='a',face='-x',gap=[0,0])])
            self.assertAlmostEqual(parts.plan(spec)['b']['world'][0],-scale)

    def test_rebuild_scope(self):
        before = parts.plan(self.spec)
        self.items[-1]['size'][0:2] = [150,150]
        after = parts.plan(self.spec)
        self.assertEqual(parts.rebuild_ids(before,after,'cap'),['cap','snow'])
        self.assertRaises(ValueError,parts.rebuild_ids,before,after,'plate_bad')
        self.assertRaises(ValueError,parts.rebuild_ids,before,before,'cap')
        self.assertRaises(ValueError,parts.rebuild_ids,before,after,'stud_a')

    def test_reopened_bounds_reject_drift(self):
        plan=parts.plan(self.spec)
        def report():
            return {k:{field:row[field] for field in ('world','size','material','parent')}
                    for k,row in plan.items()}
        parts.verify(plan,report())
        for field,value in [('world',[0,0,.859]),('size',[.18,.18,.019]),
                            ('material','brass'),('parent',None)]:
            actual=report()
            actual['snow'][field]=value
            self.assertRaises(ValueError,parts.verify,plan,actual)

    def test_cli_does_not_publish_failed_build(self):
        parser=argparse.ArgumentParser()
        parts.register(parser.add_subparsers(dest='action',required=True))
        def call(*args):
            return parts.command(root,parser.parse_args(['parts',*args]))
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.assertIn('steel',call('materials'))
            self.assertIn('foot',call('plan',str(EXAMPLE)))
            with patch('bvl.parts._run',side_effect=RuntimeError('failed')):
                self.assertRaises(RuntimeError,call,'build',str(EXAMPLE),'--name','test')
            self.assertFalse((root/'parts/test').exists())
            self.assertRaises(ValueError,call,'build',str(EXAMPLE),'--name','../x')
            self.assertRaises(ValueError,call,'build',str(EXAMPLE),'--name','t','--from-run','test')
