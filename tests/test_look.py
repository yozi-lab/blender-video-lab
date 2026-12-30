"""Look development is independent from human approval and formal render devices."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
import struct
import zlib

from bvl import approval, cli, look, look_study, pipeline, project
from bvl.storage import read_json, write_json


def picture():
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 32, 16, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress((b'\0' + b'\x80\x60\x40'*32)*16)) + chunk(b'IEND', b''))


class LookTests(TestCase):
    def setUp(self):
        area = TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.mock('bvl.cli.ROOT', new=self.root)
        self.mock('bvl.tools.blender', return_value='fake')
        self.mock('bvl.tools.version', return_value='5.2.6')
        self.mock('bvl.inspection.inspect', return_value={'passed': True})
        self.mock('subprocess.run', side_effect=self.blender)
        self.source = self.root/'input.json'
        self.p = read_json(cli.EXAMPLE)
        self.p.update(require_look=True)
        self.p['render'].update(width=32, height=16)
        self.p['shots'][1]['look_frames'] = [7,8]
        self.card = self.root/'grade.json'

    def mock(self, *args, **kwargs):
        m = patch(*args, **kwargs)
        self.addCleanup(m.stop)
        return m.start()

    def blender(self, argv, **kw):
        self.assertIn('--disable-autoexec', argv)
        if argv[-4] == '--':
            for n in argv[-1].split(','):
                (Path(argv[-2])/f'frame_{int(n):04d}.png').write_bytes(picture())
        else:
            Path(argv[-2]).write_bytes(b'BLENDER fixture')

    def build(self):
        write_json(self.source, self.p)
        self.run_dir = project.create(self.source, self.root/'runs')
        pipeline.build(self.run_dir, self.p)
        self.name = self.run_dir.name

    def look(self, *args):
        return cli.main(['look', self.name, *args])

    def prepare(self, stage):
        report = self.look('--render')
        self.assertEqual(report['stage'], stage)
        self.assertEqual(report['state'], 'review')
        card = report['card']
        self.assertEqual(set(card['shots']['orbit']['frames']), {'1','7','8','14','28'})
        for key, shot in card['shots'].items():
            for n in shot['frames']:
                shot['frames'][n] = f'{key} 左侧 F{n} 接缝齐整，主体轮廓清楚'
            for i, item in enumerate(shot['scores']):
                shot['scores'][item] = 5 if i == 0 else 4
        return card

    def submit(self, card):
        write_json(self.card, card)
        return self.look('--submit', str(self.card))

    def test_new_projects_protected_legacy_opt_in_and_schema(self):
        new = read_json(Path(cli.main(['init','fresh'])['project']))
        self.assertTrue(new['require_look'])
        self.assertFalse(project.plan(read_json(cli.EXAMPLE))['require_look'])
        for bad in (1, 'true', [], None):
            with self.assertRaises(ValueError):
                project.plan(dict(self.p, require_look=bad))
        shot = self.p['shots'][0]
        for change in ({'atelier':'model'}, {'look_frames':[0]}, {'look_frames':[21]},
                       {'look_frames':[True]}, {'look_frames':'1'}, {'look_frames': [2,2]}):
            with self.assertRaises(ValueError):
                project.plan(dict(self.p, shots=[dict(shot, **change)]))
        for mode in ['model','surface','light']:
            project.plan(dict(self.p, shots=[dict(self.p['shots'][1], atelier=mode)]))

    def test_production_and_draft_blocked_before_side_effects(self):
        self.build()
        for args in [['run',str(self.source)], ['preview',self.name,'--draft','--name','a'],
                     ['render',self.name], ['resume',self.name], ['finish',self.name],
                     ['dispatch',self.name,'--share','/'], ['submit',self.name,'--share','/']]:
            with self.subTest(args=args), self.assertRaisesRegex(approval.Pending, '美术'):
                cli.main(args)
        self.assertFalse((self.run_dir/'mode.json').exists())
        self.assertEqual(len(list((self.root/'runs').glob('*/project.json'))),1)

    def test_no_skipping_missing_frames_or_rescoring(self):
        self.build()
        card = self.prepare('model')
        for change in ('stage','evidence','frame','shot','score','bool','note'):
            import copy
            bad = copy.deepcopy(card)
            orbit = bad['shots']['orbit']
            if change in ('stage','evidence'):
                bad[change] = 'light'
            elif change == 'frame':
                del orbit['frames']['1']
            elif change == 'shot':
                del bad['shots']['tick']
            elif change == 'note':
                orbit['frames']['8'] = ' '
            else:
                orbit['scores'][next(iter(orbit['scores']))] = True if change == 'bool' else 6
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.submit(bad)
        orbit = card['shots']['orbit']
        orbit['scores'] = dict(zip(orbit['scores'], [5,5,5,3]))
        with self.assertRaises(ValueError):
            self.submit(card)
        orbit['fix'] = '加厚支座，补上止推轴承'
        blocked = self.submit(card)
        self.assertEqual(blocked['state'],'revise')
        self.assertEqual(blocked['stage'],'model')
        with self.assertRaises(ValueError):
            self.submit(card)
        with self.assertRaises(ValueError):
            self.look('--render')
        result = self.look('--repair')
        revised = read_json(Path(result['project']))
        self.assertEqual(revised['version'], 2)
        self.assertEqual(revised['shots'][1]['atelier'], 'model')
        self.assertEqual(project.load(self.run_dir),self.p)
        self.assertEqual(self.look()['state'],'revise')

    def test_hard_defect_and_minimum_total(self):
        self.build()
        card = self.prepare('model')
        a,b = card['shots'].values()
        a.update(blockers=['F1 轮轨悬浮'],fix='降低车身修正间距')
        b.update(scores=dict.fromkeys(b['scores'],4),fix='调整主体支架的尺度')
        result = self.submit(card)
        self.assertEqual(set(result['repairs']), {'tick','orbit'})

    def test_progress_rechecks_proofs_and_keeps_human_approval(self):
        self.build()
        for stage in ['model','surface','light']:
            with self.assertRaises(approval.Pending):
                approval.require(self.run_dir,self.p)
            card = self.prepare(stage)
            self.submit(card)
        self.assertEqual(self.look()['state'],'passed')
        self.assertIsNone(approval.require(self.run_dir,self.p))
        with self.assertRaisesRegex(approval.Pending,'审批'):
            approval.require(self.run_dir,dict(self.p, require_approval=True))
        proof = next((self.run_dir/'look'/'model').rglob('*.png'))
        proof.write_bytes(b'broken')
        with self.assertRaises(approval.Pending):
            approval.require(self.run_dir,self.p)

    def test_placeholder_reviews_and_overwriting_a_grade_are_rejected(self):
        self.build()
        card = self.prepare('model')
        orbit = card['shots']['orbit']
        notes = dict(orbit['frames'])
        for generic in ('通过', '所有角度看起来都非常棒'):
            orbit['frames'] = dict.fromkeys(notes, generic)
            with self.assertRaises(ValueError):
                self.submit(card)
        orbit['frames'] = notes
        orbit.update(blockers=['F14 左侧轴套断裂'],fix='重新连接左端轴套')
        self.submit(card)
        orbit['blockers'] = []
        write_json(self.run_dir/'look/model/decision/score.json', card)
        with self.assertRaisesRegex(ValueError, '回执'):
            self.look()

    def test_critique_must_match_the_current_frames_and_survive_recheck(self):
        self.build()
        card = self.prepare('model')
        write_json(self.card, card)
        args = SimpleNamespace(render=False, submit=self.card, repair=False, critique='blind-v1')
        review = Mock(side_effect=ValueError('独立审图未通过'))
        folder = self.run_dir/'look'/'model'
        with patch.dict('sys.modules', {'bvl.critique': SimpleNamespace(require_review=review)}):
            with self.assertRaisesRegex(ValueError, '独立审图未通过'):
                look.command(self.run_dir, self.p, args)
            self.assertFalse((folder/'decision').exists())
            frames = {key: {int(n): folder/key/f'frame_{int(n):04d}.png' for n in shot['frames']}
                      for key, shot in card['shots'].items()}
            sources = {key: self.run_dir/'shots'/key/'scene.blend' for key in frames}
            review.assert_called_once_with(self.root/'runs', 'blind-v1', 'model', frames, sources)
            review.side_effect = None
            review.return_value = '1'*64
            self.assertEqual(look.command(self.run_dir, self.p, args)['stage'], 'surface')
            self.assertEqual(self.look()['stage'], 'surface')
            review.return_value = '2'*64
            with self.assertRaisesRegex(ValueError, '审图'):
                self.look('--render')
            self.assertFalse((folder.parent/'surface').exists())
            with self.assertRaisesRegex(approval.Pending, '审图'):
                approval.require(self.run_dir, self.p)
            write_json(folder/'decision'/'score.json', card)
            with self.assertRaisesRegex(ValueError, '回执'):
                self.look()

    def test_study_critique_uses_project_runs_and_packed_source(self):
        source = self.root/'inspect.blend'
        source.write_bytes(b'BLENDER inspect')
        def probe(cmd, **kwargs):
            write_json(Path(cmd[-1]), dict(width=32, height=16, frames=1))
        cmd = ['look-study', 'inspect']
        with patch('subprocess.run', side_effect=probe):
            cli.main(cmd+['--blend', str(source)])
        card = cli.main(cmd+['--render'])['card']
        scene = card['shots']['scene']
        scene['scores'] = dict.fromkeys(scene['scores'], 5)
        scene['frames']['1'] = 'F1 支座四周和地面完全接触'
        write_json(self.card, card)
        args = cli.parser().parse_args(cmd+['--submit', str(self.card)])
        args.critique = 'inspect-model'
        review = Mock(return_value='a'*64)
        runs = self.root/'runs'
        run = runs/'studies'/'inspect'
        with patch.dict('sys.modules', {'bvl.critique': SimpleNamespace(require_review=review)}):
            look_study.command(runs, args)
            review.assert_called_once_with(runs, 'inspect-model', 'model',
                                           {'scene': {1: run/'look/model/scene/frame_0001.png'}},
                                           {'scene': run/'shots/scene/scene.blend'})
            review.side_effect = ValueError('独立审图失效')
            with self.assertRaisesRegex(ValueError, '独立审图失效'):
                cli.main(cmd+['--check', str(source)])

    def test_custom_study_hashes_source_and_blocks_until_reviews_pass(self):
        source = self.root/'input.blend'
        source.write_bytes(b'BLENDER study')
        def probe(cmd, **kwargs):
            self.assertIn('--disable-autoexec', cmd)
            write_json(Path(cmd[-1]),dict(width=32, height=16, frames=5))
        cmd = ['look-study','prop']
        with patch('subprocess.run', side_effect=probe):
            status = cli.main(cmd+['--blend',str(source),'--event','2'])
            self.assertEqual(status['stage'],'model')
            with self.assertRaises(FileExistsError):
                cli.main(cmd+['--blend',str(source)])
        with self.assertRaises(approval.Pending):
            cli.main(cmd+['--check',str(source)])
        for stage in ('model','surface','light'):
            report = cli.main(cmd+['--render'])
            self.assertEqual(report['stage'],stage)
            card = report['card']
            asset = card['shots']['scene']
            self.assertEqual(set(asset['frames']),{'1','2','3','5'})
            asset['scores'] = dict.fromkeys(asset['scores'],5)
            asset['frames'] = {n:f'F{n} 右上支架稳定，连接紧密' for n in asset['frames']}
            write_json(self.card, card)
            cli.main(cmd+['--submit',str(self.card)])
        self.assertEqual(cli.main(cmd+['--check',str(source)])['state'],'passed')
        source.write_bytes(b'BLENDER changed')
        with self.assertRaises(ValueError):
            cli.main(cmd+['--check',str(source)])

    def test_stale_card_and_invalid_render(self):
        self.build()
        card = self.prepare('model')
        self.build()
        self.prepare('model')
        with self.assertRaises(ValueError):
            self.submit(card)
        self.build()
        with patch('subprocess.run'), self.assertRaises((ValueError,RuntimeError)):
            self.look('--render')
        self.assertEqual(self.look()['state'],'render')
