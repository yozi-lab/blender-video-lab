"""The trial images, not a separate rerender, are the mandatory review inputs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bvl import cli, project
from bvl.storage import read_json, write_json
from test_critique import png


class ReferenceGate(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.runs = self.root/'runs'
        self.source = self.root/'test.blend'
        self.source.write_bytes(b'BLENDER-test')
        self.cmd = ['look-study','independent']
        self.run = self.runs/'studies/independent'
        for attr, new in [('bvl.cli.ROOT',self.root), ('bvl.tools.version',lambda:'5.2.6'),
                          ('bvl.tools.blender',lambda:'fake'), ('bvl.look._draw',self.draw)]:
            p = patch(attr,new)
            p.start()
            self.addCleanup(p.stop)
        self.ref = self.root/'reference.png'
        self.ref.write_bytes(png(20))
        self.analyze('train','scene')

    def draw(self, run, packet, stage, dest, selection):
        for key, numbers in selection.items():
            (dest/key).mkdir()
            for n in numbers:
                (dest/key/f'frame_{n:04d}.png').write_bytes(png(21))

    def analyze(self, prefix, shot):
        for stage in ['model','surface','light']:
            path = self.root/'goal.json'
            write_json(path,dict(title='车头',stage=stage,builder='maker', shots={
                'cab':dict(name='车头',goal='前缘与参考的窗框对齐',shot=shot,frame=1,
                           reference=str(self.ref), anchors=[dict(id='edge',axis='x',edge='rise',
                           ref=[0,0,1,1],sample=[0,0,1,1],tolerance=.025)])}))
            cli.main(['critique',prefix+'-'+stage,'--analyze',str(path)])

    def register(self, *extra):
        def probe(cmd, **kw):
            write_json(Path(cmd[-1]),dict(width=80,height=40,frames=1))
        with patch('bvl.look_study.subprocess.run',side_effect=probe):
            return cli.main(self.cmd+['--blend',str(self.source),'--references','train',*extra])

    def review(self, trial, issues=None):
        independent = trial['independent']
        packet = Path(independent['packet'])
        self.assertEqual((packet/'cab-render.png').read_bytes(),
                         (Path(trial['folder'])/'scene/frame_0001.png').read_bytes())
        card = read_json(packet/'card.json')
        card['reviewer'] = 'critic-'+trial['stage']
        card['shots']['cab'].update(observation='左侧窗框到车门之间垂直收边整齐',issues=issues or [])
        write_json(self.root/'review.json',card)
        return cli.main(['critique',independent['name'],'--submit',str(self.root/'review.json')])

    def submit(self, trial, *more):
        card = trial['card']
        for shot in card['shots'].values():
            shot['scores'] = dict.fromkeys(shot['scores'],5)
            shot['frames']['1'] = '左侧窗框边缘清晰没有可见穿插'
        write_json(self.root/'grade.json',card)
        return cli.main(self.cmd+['--submit',str(self.root/'grade.json'),*more])

    def test_all_gates_auto_bind_and_recheck(self):
        self.register()
        for stage in ['model','surface','light']:
            trial = cli.main(self.cmd+['--render'])
            self.assertEqual(trial['stage'],stage)
            with self.assertRaisesRegex(ValueError,'独立审图'):
                self.submit(trial)
            self.assertFalse((Path(trial['folder'])/'decision').exists())
            self.assertEqual(self.review(trial)['state'],'matched')
            with self.assertRaises(ValueError):
                self.submit(trial,'--critique','elsewhere')
            self.submit(trial)
            self.assertIn('critique',read_json(Path(trial['folder'])/'decision/score.json'))
        self.assertEqual(cli.main(self.cmd+['--check',str(self.source)])['state'],'passed')
        self.ref.write_bytes(png(22))
        with self.assertRaises(ValueError):
            cli.main(self.cmd+['--check',str(self.source)])

    def test_revise_stops_high_score_and_does_not_publish_next_gate(self):
        self.register()
        trial = cli.main(self.cmd+['--render'])
        self.review(trial,[dict(region='车窗',problem='窗框悬空',fix='连接立柱',severity='major')])
        self.assertEqual(cli.main(self.cmd)['state'],'revise')
        with self.assertRaises(ValueError):
            self.submit(trial)
        self.assertFalse((self.run/'look/surface').exists())
        bound = trial['independent']['name']
        self.assertNotIn('template', cli.main(['critique',bound]))
        with self.assertRaisesRegex(ValueError,'新版本'):
            cli.main(['critique',bound,'--candidate',str(self.root/'grade.json')])

    def test_changed_analysis_and_invalid_coverage_fail_closed(self):
        self.register()
        (self.runs/'critiques/train-light/reference.json').write_text('{}')
        with self.assertRaises(ValueError):
            cli.main(self.cmd+['--render'])
        p = dict(read_json(cli.EXAMPLE),references='train',require_look=False)
        with self.assertRaises(ValueError):
            project.plan(p)
        write_json(self.root/'p.json',dict(p,require_look=True))
        with self.assertRaises(ValueError):
            project.create(self.root/'p.json',self.runs)

    def test_reviewer_cannot_sign_two_gates(self):
        self.register()
        first = cli.main(self.cmd+['--render'])
        self.review(first)
        self.submit(first)
        next_gate = cli.main(self.cmd+['--render'])
        next_gate['stage'] = 'model'  # attempt reuse of the model reviewer ID
        with self.assertRaisesRegex(ValueError,'审图者'):
            self.review(next_gate)
        next_gate['stage'] = 'surface'
        self.assertEqual(self.review(next_gate)['state'],'matched')

    def test_clearance_evidence_remains_bound_after_registration(self):
        with patch('bvl.clearance.require',return_value=dict(sha256='c'*64)):
            self.register('--clearance','movement')
        with patch('bvl.clearance.require',return_value=dict(sha256='e'*64)):
            with self.assertRaisesRegex(ValueError,'净空'):
                cli.main(self.cmd+['--render'])

    def test_standard_snapshot_retains_required_reviews(self):
        p = read_json(cli.EXAMPLE)
        self.analyze('fixture',p['shots'][0]['id'])
        p.update(shots=p['shots'][:1],references='fixture',require_look=True)
        write_json(self.root/'p.json',p)
        run = project.create(self.root/'p.json',self.runs)
        self.assertEqual(project.load(run)['references'],'fixture')
        (self.runs/'critiques/fixture-model/reference.json').write_text('{}')
        with self.assertRaises(ValueError):
            project.load(run)
