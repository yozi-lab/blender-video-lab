"""Offline authorization state and media lineage. All inputs are inert fixtures."""
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from bvl import cli
from bvl.storage import digest, read_json, write_json


class AssistTests(TestCase):
    def setUp(self):
        ctx = tempfile.TemporaryDirectory()
        self.addCleanup(ctx.cleanup)
        self.root = Path(ctx.name)
        self.runs = self.root/'runs'
        self.run = self.runs/'movie-v1'
        self.run.mkdir(parents=True)
        self.spec = self.root/'plan.json'
        self.recipe = dict(shot='a', model='manual', problem='灯光', prompt='保留轮廓',
                           keep=['手部接触','轴线'], rights='测试素材', origin='离线实验',
                           estimate_fen=50, limit_fen=100)
        self.media = self.root/'sample.mp4'
        self.media.write_bytes(b'non-media test input')
        self.base = dict(run=self.run.name, title='测试', evidence='pinned', valid=120,total=120,
                         video={'sha256':'original','path':'../../movie-v1/film.mp4'},
                         render=dict(width=1280,height=720,fps=24),
                         shots=[dict(id='a',first=1,last=120)])
        self.result = dict(passed=True,errors=[],warnings=[],source={'sha256':'original'},
                           media={'sha256':digest(self.media)},
                           comparison=dict(identical_pixels=False,frames=120))
        self.mock('bvl.cli.ROOT',new=self.root)
        self.mock('bvl.review.inspect_run',return_value=self.base)
        self.mock('bvl.candidate.inspect',return_value=self.result)
        self.mock('subprocess.run',side_effect=AssertionError('no render or encoding'))
        self.url = 'https://samples.example.com/video.mp4?signature=private'
        self.mock('os.environ',new={'BVL_REFERENCE_URL':self.url,'ARK_API_KEY':'dummy'})

    def mock(self,*a,**kw):
        p=patch(*a,**kw)
        self.addCleanup(p.stop)
        return p.start()

    def cmd(self,*args):
        return cli.main(['assist',*map(str,args)])

    def prepare(self,**overrides):
        write_json(self.spec,{**self.recipe,**overrides})
        return self.cmd('prepare',self.run.name,'--name','trial','--plan',self.spec)

    def receive(self,fee=40):
        return self.cmd('receive','trial','--file',self.media,'--actual-fen',fee)

    def sign(self,result,verdict='accept'):
        return self.cmd('decide','trial','--token',result['token'],'--decision',verdict,
                        '--note','逐帧看过形状与运动','--confirm-quality')

    def cloud(self,**kw):
        self.mock('bvl.candidate.probe',return_value=dict(width=1280,height=720,fps=24,
                  frames=120,duration=5,cfr=True,audio=False,subtitles=False))
        return self.prepare(model='seedance-2.5',reference='sample.mp4',resolution='720p',**kw)

    def test_requires_explicit_bounded_plan_and_no_side_effects(self):
        for item in [dict(first=0),dict(last=121),dict(shot='../../test'),dict(limit_fen=-1),
                     dict(estimate_fen=101),dict(rights=''),dict(prompt=''),dict(code='arbitrary')]:
            with self.subTest(item=item),self.assertRaises(ValueError):
                self.prepare(**item)
        self.assertEqual(self.prepare()['state'],'planned')
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual(list(self.run.iterdir()),[])

    def test_reuse_and_revoke(self):
        from bvl import assist
        info=self.prepare()
        receipt=self.receive()
        with self.assertRaises(ValueError):
            self.sign(info)
        approved=self.sign(receipt)
        self.assertEqual(approved['state'],'accepted')
        result=assist.bind(self.run,self.base['evidence'],['trial'],[{'shot':'a','in':1,'out':120}])
        self.assertEqual(result[0]['first'],1)
        self.assertEqual(result[0]['last'],120)
        with self.assertRaises(ValueError):
            assist.bind(self.run,'other',['trial'],[{'shot':'a','in':1,'out':120}])
        self.sign(approved,'reject')
        with self.assertRaises(ValueError):
            assist.validate_bindings(self.run,self.base['evidence'],result)

    def test_rehearsal_can_never_replace_the_original(self):
        self.prepare()
        self.result['comparison']['identical_pixels']=True
        received=self.receive()
        with self.assertRaises(ValueError):
            self.sign(received)

    def test_mismatch_or_over_budget_never_accepted(self):
        self.prepare()
        self.result['passed']=False
        r=self.receive(102)
        with self.assertRaises(ValueError):
            self.sign(r)
        self.assertEqual(r['actual_fen'],102)

    def test_authorized_once_and_token_refresh(self):
        submit=self.mock('bvl.providers.submit',return_value='paid-id')
        req=self.cloud()
        self.assertNotIn('private',str(req))
        with self.assertRaises(ValueError):
            self.cmd('send','trial','--token',req['token'],'--confirm')
        with self.assertRaises(ValueError):
            self.cmd('authorize','trial','--token',req['token'],'--scope','cloud','--limit-fen',1)
        with self.assertRaises(ValueError):
            self.cmd('authorize','trial','--token',req['token'],'--scope','cloud','--limit-fen',100)
        auth=self.cmd('authorize','trial','--token',req['token'],'--scope','cloud','--limit-fen',100,'--confirm-urls')
        with self.assertRaises(ValueError):
            self.cmd('send','trial','--token',req['token'],'--confirm')
        with patch.dict('os.environ',{'BVL_REFERENCE_URL':'https://different.example.com/file.mp4'}):
            with self.assertRaises(ValueError):
                self.cmd('send','trial','--token',auth['token'],'--confirm')
        submit.assert_not_called()
        sent=self.cmd('send','trial','--token',auth['token'],'--confirm')
        self.assertEqual(sent['state'],'submitted')
        with self.assertRaises(ValueError):
            self.cmd('send','trial','--token',sent['token'],'--confirm')
        submit.assert_called_once()
        for file in self.runs.rglob('*.json'):
            self.assertNotIn('signature=private',file.read_text())

    def test_unknown_request_blocks_retry(self):
        self.mock('bvl.providers.submit',side_effect=RuntimeError('private'))
        plan=self.cloud()
        auth=self.cmd('authorize','trial','--token',plan['token'],'--scope','cloud','--limit-fen',100,'--confirm-urls')
        with self.assertRaisesRegex(ValueError,'未知'):
            self.cmd('send','trial','--token',auth['token'],'--confirm')
        info=self.cmd('status','trial')
        self.assertEqual(info['state'],'uncertain')
        with self.assertRaises(ValueError):
            self.cmd('send','trial','--token',info['token'],'--confirm')
        self.base['evidence']='updated'
        self.cmd('reconcile','trial','--token',info['token'],'--job-id','task-123','--note','服务方已核实')
        with patch('bvl.providers.status',return_value={'state':'failed','usage':{'total_tokens':33},'url':self.url}):
            failed=self.cmd('poll','trial')
        self.assertEqual(failed['usage'],{'total_tokens':33})
        self.assertNotIn('signature=private',str(failed))
        self.assertEqual(self.cmd('ledger')['unsettled'],1)
        self.cmd('settle','trial','--token',failed['token'],'--note','核对账单','--actual-fen',25,'--work-minutes',6)
        totals=self.cmd('ledger')
        self.assertEqual((totals['known_fen'],totals['unsettled'],totals['work_minutes']),(25,0,6))

    def test_tampered_authorization_never_sends(self):
        from bvl import review
        plan=self.cloud()
        self.cmd('authorize','trial','--token',plan['token'],'--scope','cloud','--limit-fen',100,'--confirm-urls')
        path=self.runs/'assist/trial/attempt.json'
        row=read_json(path)
        row.pop('sha256')
        row['plan']['limit_fen']=900
        row['sha256']=review._fingerprint(row)
        write_json(path,row)
        with self.assertRaises(ValueError):
            self.cmd('send','trial','--token',row['sha256'],'--confirm')

    def test_missing_key_does_not_create_uncertain_job(self):
        plan=self.cloud()
        auth=self.cmd('authorize','trial','--token',plan['token'],'--scope','cloud','--limit-fen',100,'--confirm-urls')
        with patch.dict('os.environ',{'ARK_API_KEY':''}),self.assertRaises(ValueError):
            self.cmd('send','trial','--token',auth['token'],'--confirm')
        self.assertEqual(self.cmd('status','trial')['state'],'authorized')

    def test_changed_files_and_wrong_range(self):
        self.prepare()
        r=self.receive()
        (self.runs/'assist/trial/candidate.mp4').write_bytes(b'modified')
        with self.assertRaises(ValueError):
            self.sign(r)
        self.base['evidence']='new'
        self.assertFalse(self.cmd('status','trial')['source_current'])

    def test_partial_clip_or_duplicate_cannot_replace(self):
        from bvl import assist
        self.prepare(first=9,last=45)
        self.sign(self.receive())
        source=[{'shot':'a','in':1,'out':50}]
        selected=assist.bind(self.run,'pinned',['trial'],source)
        self.assertEqual((selected[0]['first'],selected[0]['last']),(9,45))
        for selection in [[{'shot':'a','in':10,'out':100}],source+[{'shot':'a','in':20,'out':60}]]:
            with self.assertRaises(ValueError):
                assist.bind(self.run,'pinned',['trial'],selection)
        with self.assertRaises(ValueError):
            assist.bind(self.run,'pinned',['trial','trial'],source)

    def test_local_single_authorization(self):
        self.mock('bvl.candidate.probe',return_value=dict(width=1280,height=720,fps=16,
                  frames=81,duration=81/16,cfr=True,audio=False,subtitles=False))
        upload=self.mock('bvl.local_video.upload_depth',return_value='bvl-'+digest(self.media)[:16]+'.mp4')
        submit=self.mock('bvl.local_video.submit',return_value={'id':'local_job'})
        with self.assertRaises(ValueError):
            self.prepare(model='wan-vace-1.3b',reference='sample.mp4',estimate_fen=0,limit_fen=0)
        req=self.prepare(model='wan-vace-1.3b',reference='sample.mp4',estimate_fen=0,limit_fen=0,
                         endpoint='drop_boundary')
        auth=self.cmd('authorize','trial','--token',req['token'],'--scope','local','--limit-fen',0)
        upload.assert_not_called()
        result=self.cmd('send','trial','--token',auth['token'],'--confirm')
        self.assertEqual(result['state'],'submitted')
        upload.assert_called_once()
        submit.assert_called_once()
        with patch('bvl.local_video.query',return_value={'status':'succeeded','files':['clip.mp4']}):
            self.assertEqual(self.cmd('poll','trial')['state'],'succeeded')
        with self.assertRaisesRegex(ValueError,'任务号'):
            self.receive(0)
        with self.assertRaisesRegex(ValueError,'任务号'):
            self.cmd('receive','trial','--file',self.media,'--actual-fen',0,'--job-id','wrong')
        r=self.cmd('receive','trial','--file',self.media,'--actual-fen',0,'--job-id','local_job')
        self.assertEqual(r['state'],'review')

    def test_source_changed_during_intake_cannot_pass(self):
        self.prepare()
        self.result['source']['sha256']='changed'
        with self.assertRaisesRegex(ValueError,'原片'):
            self.receive()
        self.assertFalse((self.runs/'assist/trial/candidate.mp4').exists())

    def test_replacement_selected_only_inside_edit_staging(self):
        from bvl import conform
        from test_storyboard import image
        from bvl.storage import write_json
        f=self.run/'shots'/'a'/'frames'
        f.mkdir(parents=True)
        for n in [1,2,3]:
            (f/f'frame_{n:04d}.png').write_bytes(image(bytes([1,2,3])))
        work=self.root/'work'
        work.mkdir()
        p=dict(render=dict(fps=24,width=32,height=16,samples=1),shots=[dict(id='a',frames=3)])
        clips=[dict(shot='a',first=1,last=3,**{'in':1,'out':3})]
        with patch('bvl.replacement.extract',return_value={('a',2):self.root/'other.png'}):
            (self.root/'other.png').write_bytes(image(bytes([5,6,7])))
            conform._prepare(work,self.run,p,clips,None,replacements=[{'name':'trial'}])
        self.assertEqual((work/'shots/clip-1/frames/frame_0002.png').read_bytes(),(self.root/'other.png').read_bytes())
        self.assertEqual((f/'frame_0002.png').read_bytes(),image(bytes([1,2,3])))

    def test_end_to_end_post_rejects_withdrawn_material(self):
        self.base.update(run=self.run.name,id='test',version=1)
        self.base['video']['audio']=False
        self.base['shots'][0].update(sceneHash='job',sequenceHash='png')
        project=dict(id='test',title='sample',version=1,render=self.base['render'],
                     shots=[dict(id='a',frames=120)])
        self.mock('bvl.review._archive',return_value=(project,{},{}))
        self.mock('bvl.motion.analyze',return_value=dict(shots=[],issues=[],status='measured'))
        self.mock('bvl.cuts._decode',side_effect=lambda r,k,i,n:iter([bytes([v]*5184) for v in range(i,i+n)]))
        self.prepare(first=5,last=12)
        received=self.receive()
        accepted=self.sign(received)
        path=self.root/'cut.json'
        write_json(path,{'test':{'replacements':['trial']}})
        cli.main(['post',self.run.name,'--name','cut','--plan',str(path)])
        meta=read_json(self.runs/'post/cut/post.json')
        self.assertEqual(meta['films'][0]['replacements'][0]['decision'],accepted['token'])
        status=cli.main(['post-check','cut'])['films'][0]
        self.assertFalse(status['approved'])
        cli.main(['post-decision','cut','--film','test','--decision','approve','--token',status['token']])
        self.sign(accepted,'reject')
        with patch('bvl.conform.publish') as export:
            with self.assertRaisesRegex(ValueError,'候选'):
                cli.main(['post-export','cut','--film','test'])
            export.assert_not_called()
        self.assertEqual(self.cmd('ledger')['adopted_seconds'],0)

    def test_extract_exact_count_in_private_area_only(self):
        from bvl import replacement
        from types import SimpleNamespace
        self.prepare(first=2,last=3)
        approved=self.sign(self.receive())
        self.assertEqual(approved['state'],'accepted')
        path=self.runs/'assist/trial/candidate.mp4'
        record=dict(name='trial',shot='a',first=2,last=3,sha256=digest(path))
        def fake(cmd,**kwargs):
            self.assertIn('-an',cmd)
            self.assertIn('-sn',cmd)
            self.assertEqual(cmd[cmd.index('-fps_mode')+1],'passthrough')
            for i in range(1,n+1):
                Path(cmd[-1]%i).write_bytes(b'fixture')
            return SimpleNamespace(returncode=0,stderr=b'')
        with patch('subprocess.run',side_effect=fake),patch('bvl.render.valid_png',return_value=True):
            for n in (1,3,2):
                args=(self.root/str(n),self.run,[record],self.base['render'])
                if n==2:
                    self.assertEqual(set(replacement.extract(*args)),{('a',2),('a',3)})
                else:
                    with self.assertRaises(ValueError):
                        replacement.extract(*args)
        self.assertEqual(list(self.run.iterdir()),[])

    def test_demo_is_non_adoptable_and_integrity_checked(self):
        def base(path,spec):
            return dict(self.base,run=path.name)
        src=dict(width=1280,height=720,fps=24,frames=120,audio=False,subtitles=False)
        def compare(path,source,first,last):
            same=path==source and last==120
            return dict(passed=same,source=src,media=src,errors=[] if same else ['帧数'],
                        comparison=dict(identical_pixels=same))
        for name in ('movie-v1','movie-v2'):
            (self.runs/name).mkdir(exist_ok=True)
            (self.runs/name/'film.mp4').write_bytes(b'inert')
        with patch('bvl.review.inspect_run',side_effect=base),patch('bvl.candidate.inspect',side_effect=compare):
            r=self.cmd('demo','movie-v1','movie-v2','--name','control')
            self.assertEqual(self.cmd('ledger')['attempts'],[])
            self.assertTrue(self.cmd('demo-check','control')['verified'])
            meta=read_json(Path(r['manifest']))
            self.assertFalse(meta['films'][0]['adoptable'])
            meta['films'][0]['adoptable']=True
            write_json(Path(r['manifest']),meta)
            with self.assertRaises(ValueError):
                self.cmd('demo-check','control')
            with self.assertRaises(ValueError):
                self.cmd('status','control')
