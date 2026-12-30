from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import zlib
import struct

from bvl import cli, critique
from bvl.storage import read_json, write_json


def png(x):
    def chunk(t, b):
        return struct.pack('>I', len(b))+t+b+struct.pack('>I', zlib.crc32(t+b))
    row = b'\0' + bytes([20])*x + bytes([180])*(80-x)
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',80,40,8,0,0,0,0))
            +chunk(b'IDAT', zlib.compress(row*40))+chunk(b'IEND', b''))


class CritiqueTest(TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        p = patch.object(cli,'ROOT',self.root)
        p.start()
        self.addCleanup(p.stop)
        for i,x in enumerate([20,34,21,25]):
            (self.root/f'{i}.png').write_bytes(png(x))
            (self.root/f'{i}.blend').write_bytes(b'BLENDER'+bytes([i]))
        self.plan = dict(title='试验', builder='maker', stage='model', shots={
            'a':dict(shot='scene',name='入洞',frame=49,goal='观察门框右边缘',
                     reference='0.png',render='1.png',source='1.blend',
                     anchors=[dict(id='arch',axis='x',ref=[0,0,1,1],sample=[0,0,1,1],
                                   edge='rise',tolerance=.02)])})
        self.folder = self.root/'runs/critiques/test'

    def cmd(self, mode='', value=None):
        args = ['critique','test']
        if mode:
            write_json(self.root/'input.json',value)
            args.extend([mode,str(self.root/'input.json')])
        return cli.main(args)

    def card(self, status, reviewer='critic1'):
        data = read_json(Path(status['packet'])/'card.json')
        data['reviewer'] = reviewer
        data['shots']['a'].update(observation='门框右侧延伸到积雪附近，轮廓清晰。')
        return data

    def first(self):
        return self.cmd('--plan',self.plan)

    def candidate(self, task, v=2):
        return dict(based_on=task['based_on'],shots={'a':dict(source=f'{v}.blend',
                    render=f'{v}.png',change='调整机位以对齐右侧门框')})

    def test_roundtrip_blind_repair_recheck(self):
        r = self.first()
        self.assertEqual(r['state'],'review')
        packet = Path(r['packet'])
        brief = (packet/'brief.json').read_text()
        for secret in ('maker','anchors','1.blend','metrics','score'):
            self.assertNotIn(secret,brief)
        self.assertTrue((packet/'a-render.png').is_file())
        tasks = self.cmd('--submit',self.card(r))
        self.assertEqual('revise',tasks['state'])
        job = read_json(Path(tasks['repairs']))
        self.assertEqual(job['shots']['a']['metrics'][0]['status'],'drift')
        self.assertTrue(job['shots']['a']['tasks'])
        v = self.cmd('--candidate',self.candidate(tasks))
        self.assertNotIn('调整机位',(Path(v['packet'])/'brief.json').read_text())
        self.assertRaises(ValueError,self.cmd,'--submit',self.card(v))
        result = self.cmd('--submit',self.card(v,'critic2'))
        self.assertEqual('matched',result['state'])
        self.assertTrue(Path(result['page']).exists())
        def check(n=2,stage='model'):
            return critique.require_review(self.root/'runs','test',stage,
                   {'scene':{49:self.root/f'{n}.png'}},{'scene':self.root/f'{n}.blend'})
        self.assertTrue(check())
        self.assertRaises(ValueError,check,1)
        self.assertRaises(ValueError,check,2,'light')
        (self.root/'1.png').write_bytes(png(23))
        self.assertRaises(ValueError,self.cmd)

    def test_wrong_card_reviewer_and_missing_shot(self):
        r = self.first()
        card = self.card(r)
        for wrong in [dict(card,evidence='other'),dict(card,reviewer='maker'),dict(card,shots={})]:
            self.assertRaises(ValueError,self.cmd,'--submit',wrong)
        (Path(r['packet'])/'a-render.png').write_bytes(png(6))
        self.assertRaises(ValueError,self.cmd,'--submit',card)

    def test_repeat_and_unchanged_repair_rejected(self):
        r = self.first()
        card = self.card(r)
        task = self.cmd('--submit',card)
        self.assertRaises(ValueError,self.cmd,'--submit',card)
        for data in [self.candidate(task,1),dict(self.candidate(task),based_on='other')]:
            self.assertRaises(ValueError,self.cmd,'--candidate',data)
        v = self.cmd('--candidate',self.candidate(task,3))
        late = self.card(v,'critic2')
        self.assertEqual('revise',self.cmd('--submit',late)['state'])
        self.assertRaises(ValueError,self.cmd,'--candidate',self.candidate(task))

    def test_visual_issue_blocks_good_geometry(self):
        self.plan['shots']['a']['render']='2.png'
        r=self.first()
        card=self.card(r)
        card['shots']['a']['issues']=[dict(region='下缘',problem='门框底部悬空一截',
               fix='下移门框直至与石阶接触',severity='blocker')]
        self.assertEqual('revise',self.cmd('--submit',card)['state'])

    def test_duplicate_and_invalid_frame(self):
        self.plan['shots']['b']=self.plan['shots']['a']
        self.assertRaises(ValueError,self.first)
        self.plan['shots'].pop('b')
        self.plan['shots']['a']['frame']=True
        self.assertRaises(ValueError,self.first)


    def test_analysis_before_render_and_frozen_plan(self):
        import copy
        brief=copy.deepcopy(self.plan)
        for field in ('source','render'):
            del brief['shots']['a'][field]
        r=self.cmd('--analyze',brief)
        self.assertAlmostEqual(r['shots']['a']['positions']['arch'],.25)
        self.assertRaises(FileExistsError,self.cmd,'--analyze',brief)
        self.plan['shots']['a']['anchors'][0]['tolerance']=.09
        self.assertRaises(ValueError,self.first)
        self.plan['shots']['a']['anchors'][0]['tolerance']=.02
        self.assertEqual(self.first()['state'],'review')

    def test_same_shot_refuses_mixed_sources(self):
        self.plan['shots']['b']=dict(self.plan['shots']['a'],frame=50,source='2.blend')
        self.assertRaises(ValueError,self.first)

    def test_template_and_reused_reference(self):
        r=self.first()
        task=self.cmd('--submit',self.card(r))
        template=read_json(Path(task['template']))
        self.assertEqual(template['based_on'],task['based_on'])
        self.assertEqual(set(template['shots']),{'a'})
        self.assertRaises(ValueError,self.cmd,'--candidate',self.candidate(task,0))

    def test_critique_without_score_is_rejected(self):
        for cmd in ('look','look-study'):
            self.assertRaises(ValueError,cli.main,[cmd,'trial','--critique','test'])

    def test_unreadable_reference_or_duplicate_render(self):
        (self.root/'0.png').write_bytes(png(80))
        with self.assertRaisesRegex(ValueError,'参考.*arch'):
            self.first()
        (self.root/'0.png').write_bytes(png(20))
        self.plan['shots']['b']=dict(self.plan['shots']['a'],frame=57)
        with self.assertRaisesRegex(ValueError,'重复'):
            self.first()

    def test_real_cli_study_binding_and_missing_original(self):
        # Stub only the Blender subprocess. The CLI, FFmpeg, packets and checks are real.
        cmd=['look-study','case']
        source=self.root/'2.blend'
        with patch('bvl.tools.version',return_value='5.2.6'),patch('bvl.tools.blender',return_value='blender'):
            def probe(argv,**kw):
                write_json(Path(argv[-1]),dict(width=80,height=40,frames=1))
            with patch('subprocess.run',side_effect=probe):
                cli.main(cmd+['--blend',str(source)])
            def trial(argv,**kw):
                (Path(argv[-2])/'frame_0001.png').write_bytes(png(21))
            with patch('subprocess.run',side_effect=trial),patch('bvl.render.valid_png',return_value=True):
                score=cli.main(cmd+['--render'])['card']
        scene=score['shots']['scene']
        scene.update(scores=dict.fromkeys(scene['scores'],5),frames={'1':'门框和平台接合顺畅，左边无缝。'})
        mark=self.root/'score.json'
        write_json(mark,score)
        self.plan['shots']['a'].update(frame=1,source='2.blend',render='2.png')
        r=self.first()
        submit=cmd+['--submit',str(mark),'--critique','test']
        with self.assertRaisesRegex(ValueError,'独立审图'):
            cli.main(submit)
        self.assertEqual('matched',self.cmd('--submit',self.card(r))['state'])
        self.assertEqual('surface',cli.main(submit)['stage'])
        self.assertEqual('surface',cli.main(cmd)['stage'])
        (self.root/'0.png').write_bytes(png(24))
        self.assertRaises(ValueError,cli.main,cmd)

    def test_boundary_is_not_a_lock_and_changed_analysis_is_rejected(self):
        self.plan['shots']['a']['anchors'][0]['sample']=[0,0,35/80,1]
        brief=dict(self.plan,shots={'a':{k:v for k,v in self.plan['shots']['a'].items()
                                      if k not in ('render','source')}})
        self.cmd('--analyze',brief)
        self.first()
        self.assertEqual(read_json(self.folder/'01/metrics.json')['a'][0]['status'],'uncertain')
        write_json(self.folder/'reference.json',{'shots':{}})
        with self.assertRaisesRegex(ValueError,'参考'):
            self.cmd()

    def test_observed_conflict_halts_adjustment_without_overriding_raw_data(self):
        self.plan['shots']['a']['render']='2.png'
        r=self.first()
        card=self.card(r)
        for invalid in [{'absent':.5},{'arch':True},{'arch':-1},{'arch':float('inf')}]:
            card['shots']['a']['observed']=invalid
            self.assertRaises(ValueError,self.cmd,'--submit',card)
        card['shots']['a']['observed']={'arch':.5}
        task=self.cmd('--submit',card)
        self.assertEqual('revise', task['state'])
        shot=read_json(Path(task['repairs']))['shots']['a']
        self.assertEqual('uncertain',shot['metrics'][0]['status'])
        self.assertEqual(.2625,shot['metrics'][0]['raw_actual'])
        self.assertIsNone(shot['metrics'][0]['delta'])
        self.assertIn('不一致',shot['tasks'][0]['fix'])
