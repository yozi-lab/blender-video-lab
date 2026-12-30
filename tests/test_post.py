"""Postproduction is derivative audio and metadata only. No real video operations."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from bvl import cli
from bvl.storage import write_json, read_json


class PostTests(TestCase):
    def setUp(self):
        area=TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root=Path(area.name)
        self.run=self.root/'runs'/'take1'
        self.run.mkdir(parents=True)
        self.name='unit'
        self.plan=self.root/'notes.json'
        self.proj=dict(id='sample',version=1,title='test</script>',render=dict(fps=24),shots=[
            dict(id='shot',frames=20,subtitle='A')])
        self.src=dict(valid=20,total=20,evidence='original',video={'audio':False,'path':'../../take1/film.mp4'},
                      shots=[dict(id='shot',first=1,last=20,sceneHash='test',sequenceHash='inputs')])
        self.mock('bvl.cli.ROOT',new=self.root)
        self.mock('bvl.review._archive',return_value=(self.proj,{},{}))
        self.mock('bvl.review.inspect_run',return_value=self.src)
        self.probe=self.mock('bvl.motion.analyze',return_value=dict(shots=[],issues=[],status='measured'))
        self.mock('bvl.cuts._decode',side_effect=lambda r,k,i,n:iter([bytes([v]*5184) for v in range(i,i+n)]))
        self.mock('subprocess.run',side_effect=AssertionError('no production'))
        self.before=set(self.run.iterdir())

    def mock(self, target, **kw):
        obj=patch(target,**kw)
        self.addCleanup(obj.stop)
        return obj.start()

    def build(self,name='unit',parent=None,**recipe):
        write_json(self.plan,{'sample':recipe})
        return cli.main(['post',self.run.name,'--name',name,'--plan',str(self.plan)]
                        +(['--parent',parent] if parent else []))

    def check(self,name='unit'):
        return cli.main(['post-check',name])

    def decide(self,token,decision='approve',note=None):
        args=['post-decision','unit','--film','sample','--decision',decision,'--token',token]
        return cli.main(args+(['--note',note] if note else []))

    def test_versions_non_destructive(self):
        result=self.build()
        root=Path(result['page']).parent
        self.assertNotIn('test</script>',Path(result['page']).read_text())
        self.assertTrue((root/'f01/captions.srt').is_file())
        self.assertFalse(list(root.rglob('*.mp4')))
        with self.assertRaises(FileExistsError):
            self.build()
        ver=self.check()['films'][0]
        self.assertFalse(ver['approved'])
        self.decide(ver['token'],'reject','结尾留白过多')
        with self.assertRaises(ValueError):
            self.decide(ver['token'])
        child=self.build('next','unit',cut={'target_frames':17})
        self.assertEqual(self.probe.call_count,1)
        self.assertEqual(child['films'][0]['frames'],17)
        self.assertTrue(child['films'][0]['changes'])
        self.assertFalse(self.check('next')['films'][0]['approved'])
        self.assertEqual(self.check()['films'][0]['frames'],20)
        self.assertEqual(self.before,set(self.run.iterdir()))

    def test_stale_receipt_and_paths_block(self):
        for name in ['../x','../a/b']:
            with self.assertRaises(ValueError):
                self.build(name)
        result=self.build()
        self.src['evidence']='modified'
        with self.assertRaises(ValueError):self.check()
        self.src['evidence']='original'
        (Path(result['page']).parent/'f01/timeline.json').write_text('{}')
        with self.assertRaises(ValueError):self.check()

    def test_delivery_requires_fresh_approval(self):
        self.build()
        with patch('bvl.conform.publish',return_value=self.root/'future') as publish:
            with self.assertRaises(ValueError):
                cli.main(['post-export','unit','--film','sample'])
            publish.assert_not_called()
            self.decide(self.check()['films'][0]['token'])
            cli.main(['post-export','unit','--film','sample'])
            publish.assert_called_once()
            self.assertFalse(list(self.root.rglob('*.mp4')))

    def test_draft_is_not_an_approval(self):
        self.build(voice_draft=True,note='待重录')
        with self.assertRaises(ValueError):
            self.decide(self.check()['films'][0]['token'])

    def test_partial_source_rejected(self):
        self.src['valid']=19
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse((self.root/'runs/post/unit').exists())

    def test_inherited_voice_requires_same_rate_and_replacement_to_release(self):
        (self.root/'a.wav').write_bytes(b'fixture')
        def record(*args):
            return dict(audio=False,cues=[],sha256='test')
        with patch('bvl.dubbing.mix',side_effect=record):
            self.build(voice_draft=True,voices=[dict(file='a.wav',start=1,end=4)])
            with self.assertRaisesRegex(ValueError,'重新|清空'):
                self.build('promoted','unit',voice_draft=False)
            self.proj['render']['fps']=16
            self.src['evidence']='changed'
            with self.assertRaisesRegex(ValueError,'帧率'):
                self.build('slipped','unit')
            result=self.build('clean','unit',voice_draft=False,voices=[])
            self.assertFalse(result['films'][0]['voice_draft'])

    def test_reverse_handoff(self):
        from bvl.post import handoff_errors
        ok=[{'shot':'a'},{'shot':'b'}]
        self.assertFalse(handoff_errors([['a','b']],ok))
        self.assertTrue(handoff_errors([['a','b']],ok[::-1]))
        with self.assertRaises(ValueError):
            handoff_errors([['a']],ok)

    def test_changed_candidate_voids_approval(self):
        item={'first':1,'last':20,'start':1,'end':20,'name':'a','shot':'shot',
              'path':'../../assist/a/candidate.mp4','model':'manual','decision':'ok'}
        with patch('bvl.assist.bind',return_value=[item]),patch('bvl.assist.validate_bindings') as check:
            self.build(replacements=['a'])
            self.decide(self.check()['films'][0]['token'])
            check.side_effect=ValueError('候选已退回')
            with self.assertRaisesRegex(ValueError,'候选'):
                self.check()
