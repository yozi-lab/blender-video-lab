"""Read-only integration gate. Never call an encoder, Blender or a decision command."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bvl import acceptance as gate, cli, fidelity
from bvl.storage import write_json


def plan():
    return dict(schema=1, review='notes', preview='small', parent='old', post='new',
                assist='loop', films=[dict(run=k, focus=[]) for k in ('lake','clock')])


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_join_by_run_not_position_rejects_duplicates_and_foreign_versions(self):
        items = [dict(run='clock',x=12),dict(run='lake',x=9)]
        self.assertEqual(gate.index(items, ['lake','clock'])['lake']['x'], 9)
        for rows in (items[:1], items*2, items+[dict(run='other')], [items[0]]*2):
            with self.assertRaises(ValueError):
                gate.index(rows, ['lake','clock'])

    def test_missing_names_unsafe_names_and_unknown_keys_rejected(self):
        for recipe in [dict(plan(), assist='../other'),dict(plan(),post='old'),
                       dict(plan(), films=[dict(run='x',focus=[])]*2),dict(plan(), live=True)]:
            with self.assertRaises(ValueError):
                gate.validate(recipe)

    def test_wrong_film_fails_before_opening_it(self):
        folder=self.root/'reviews'/'notes'
        folder.mkdir(parents=True)
        write_json(folder/'review.json',dict(films=[dict(run='other'),dict(run='clock')]))
        with patch('bvl.review.check',side_effect=AssertionError('extra read')):
            with self.assertRaisesRegex(ValueError,'运行'):
                gate.inputs(self.root, plan())

    def test_control_cannot_become_candidate_or_mismatch_source(self):
        source=dict(video=dict(path='original',sha256='hash'),total=48,render=dict(fps=16))
        film=dict(evidence='archive',adoptable=False,actual_fen=0,source='original',
                  candidate='original',first=1,last=48,fps=16,
                  report=dict(passed=True,errors=[],source=dict(sha256='hash'),media=dict(sha256='hash'),
                              comparison=dict(frames=48,identical_pixels=True,first=1,last=48)))
        gate.control(source,'archive',film)
        for edit in (dict(candidate='other'),dict(adoptable=True),dict(actual_fen=5),
                     dict(last=47),dict(evidence='wrong'),dict(report=dict(film['report'],passed=False))):
            with self.assertRaises(ValueError):
                gate.control(source,'archive',dict(film, **edit))

    def test_cut_clock_after_trim_uses_absolute_sample_offsets(self):
        ed=dict(fps=16,total=7,source_total=10,
                clips=[{'shot':'a','in':2,'out':4,'first':1,'last':3,'subtitle':'a'},
                       {'shot':'b','in':1,'out':4,'first':4,'last':7,'subtitle':'b'}])
        p=dict(render=dict(fps=16),shots=[dict(id='a',frames=5),dict(id='b',frames=5)])
        mapping=gate.mapping(p,ed)
        self.assertEqual(mapping[1]['source'], [6,9])
        self.assertEqual(mapping[1]['samples'], [9000,21000])
        self.assertEqual(mapping[1]['edit'], [4,7])
        for bad in (dict(ed,total=6),dict(ed,source_total=9),dict(ed,fps=24)):
            with self.assertRaises(ValueError):
                gate.mapping(p,bad)
        ed['clips'][0]['last']=4
        with self.assertRaises(ValueError):
            gate.mapping(p,ed)

    def test_unapproved_withdrawn_stale_and_draft_are_distinct(self):
        root=self.root
        meta=dict(sha256='version')
        film=dict(id='lake',edit=dict(total=12),changes=[],draft=False,audio=None,
                  motion=dict(status='measured'),evidence='content')
        yes=dict(decision='approve',version='version',evidence='content')
        for history,expected in [([], 'pending'),([yes], 'approved'),([dict(yes,version='old')],'stale'),
                                 ([yes,dict(yes,decision='reject')],'rejected')]:
            with patch('bvl.post._history',return_value=history):
                self.assertEqual(gate.decision(root,meta,film)['status'], expected)
        with patch('bvl.post._history',return_value=[yes]):
            self.assertFalse(gate.decision(root,meta,dict(film,draft=True))['approved'])

    def test_mismatch_in_preview_pixels_is_localized(self):
        with patch.object(fidelity,'_frame_hashes',side_effect=[[b'1',b'2'],[b'1',b'1']]):
            with self.assertRaisesRegex(ValueError,'22'):
                fidelity.verify_preview('src','draft',21,2,32,16)

    def test_verification_catches_changed_artifacts_and_sources(self):
        root=self.root/'acceptance'/'case'
        root.mkdir(parents=True)
        (root/'index.html').write_bytes(b'local')
        data=dict(schema=1,name='case',plan=plan(),sources={'old':'a'},films=[])
        gate.seal(root,data)
        with patch.object(gate, 'snapshot',return_value={'old':'b'}):
            with self.assertRaisesRegex(ValueError,'来源'):
                gate.check(self.root,'case')
        (root/'index.html').write_bytes(b'other')
        with self.assertRaisesRegex(ValueError,'报告'):
            gate.check(self.root,'case')

    def test_cli_rejects_overwrite_and_never_enters_operate(self):
        (self.root/'runs'/'acceptance'/'case').mkdir(parents=True)
        write_json(self.root/'plan.json',plan())
        with patch.object(cli,'ROOT',self.root), patch.object(cli,'operate',side_effect=AssertionError):
            with self.assertRaises(FileExistsError):
                cli.main(['acceptance','--plan',str(self.root/'plan.json'),'--name','case'])

    def test_changed_source_during_measurement_publishes_nothing(self):
        with patch.object(gate,'snapshot',side_effect=[{'run':'1'},{'run':'2'}]), \
             patch.object(gate,'evaluate',return_value=[]):
            with self.assertRaisesRegex(ValueError,'变化'):
                gate.publish(self.root,plan(),'case')
        self.assertEqual(list((self.root/'acceptance').iterdir()), [])
