"""Controller-only checks. Blender checks use a separate non-rendering integration test."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bvl import cli, pipeline, project
from bvl.storage import write_json, read_json, digest


def example(scene='outdoor', **options):
    return dict(id='intro', frames=4, scene=scene,
                instances=[dict(id='lamp', model='lantern@1')], **options)


def project_with(shot):
    return dict(schema=1, id='stage', title='样本', version=1,
                render=dict(width=640,height=360,fps=24,samples=4), shots=[shot])


class StageTests(unittest.TestCase):
    def test_explicit_layout_and_camera(self):
        p = project_with(example(ground='soil@1', environment={'hdri':'sun@1','rotation_deg':10},
                    cinema={'aim':'lamp','position':[2,-3,2]}, seed=42,
                    framing={'subjects':['lamp'],'safe':[.1,.1,.9,.9]}))
        self.assertEqual(project.plan(p)['frames'],4)
        from bvl.scenes.layout import references
        self.assertEqual(references(p['shots'][0]), {'soil@1':'pbr','lantern@1':'model','sun@1':'hdri'})
        project.plan(project_with(example('product')))
        project.plan(project_with(dict(scene='wheel',id='x',frames=10,cinema={'position':[0,-4,3]})))

    def test_reject_invalid_scene_contracts_before_blender(self):
        for changes in [
                {'instances':[]}, {'instances':[{'id':'main','model':'../mesh.glb'}]},
                {'instances':[{'id':'lamp','model':'lantern@1'}]*2},
                {'instances':[{'id':'lamp','model':'lantern@1','scale':0}]},
                {'instances':[{'id':'lamp','model':'lantern@1','location':[0,1,float('nan')]}]},
                {'instances':[{'id':'lamp','model':'lantern@1','script':'bad.py'}]},
                {'cinema':{'position':[2,-3,1],'aim':'missing'}},
                {'environment':{'hdri':'lantern@1'}}, {'environment':{'script':'bad'}},
                {'camera':'orbit','cinema':{'position':[0,1,3]}}, {'seed':True},
                {'framing':{'subjects':['ghost']}}, {'framing':{'subjects':['lamp'],'safe':[.8,0,.2,1]}},
                {'scene':'wheel'}, {'scene':'../sky'}, {'ground':'file:///bad'}, {'scatter':20000},
                {'grass':True}, {'ground_radius_m':0}, {'scene':'product','grass':1}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                project.plan(project_with(dict(example(),**changes)))

    def test_missing_assets_and_gate(self):
        with TemporaryDirectory() as tmp, patch.object(cli, 'ROOT',Path(tmp)):
            path=Path(tmp)/'p.json'
            write_json(path, project_with(example()))
            with patch('subprocess.run',side_effect=AssertionError('should not build')):
                for action in ('plan','build','run'):
                    with self.subTest(action=action), self.assertRaises((ValueError,FileNotFoundError)):
                        cli.main([action,str(path)])
            self.assertFalse((Path(tmp)/'runs').exists())

    def test_audit_failure_never_publishes(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            run=project.create(cli.EXAMPLE,root/'runs')
            def fake(cmd,**kwargs):
                if 'audit.py' in str(cmd):
                    self.assertIn('--disable-autoexec',cmd)
                    write_json(Path(cmd[-1]),{'passed':False,'errors':['missing texture']})
                else:
                    Path(cmd[-2]).write_bytes(b'test')
            with patch('bvl.tools.version',return_value='5.2.6'), patch('bvl.tools.blender',return_value='mock'), patch('subprocess.run',side_effect=fake):
                with self.assertRaisesRegex(ValueError,'missing texture'):
                    pipeline.build(run, project.load(run))
            self.assertFalse((run/'batch.json').exists())
            self.assertFalse((run/'shots/tick/scene.blend').exists())

    def test_reject_oversize_before_share(self):
        from bvl import exchange
        with TemporaryDirectory() as tmp:
            run=Path(tmp)
            (run/'shots/a').mkdir(parents=True)
            (run/'shots/a/scene.blend').write_bytes(b'long')
            write_json(run/'batch.json',{})
            share=run/'share'
            share.mkdir()
            with patch.object(exchange,'MAX_SCENE_BYTES',1),self.assertRaisesRegex(ValueError,'2 GiB'):
                exchange.submit(run,share,{'jobs':[{'id':'a'}]})
            self.assertFalse((share/'inbox').exists())

    def test_scene_changed_during_independent_check_does_not_publish(self):
        with TemporaryDirectory() as tmp:
            run = project.create(cli.EXAMPLE, Path(tmp)/'runs')
            def tamper(scene, *args):
                scene.write_bytes(b'not what was inspected')
                return {'passed': True}
            def build(cmd, **kwargs):
                Path(cmd[-2]).write_bytes(b'original')
            with patch('bvl.tools.version',return_value='5.2.6'), patch('bvl.tools.blender',return_value='mock'), \
                    patch('subprocess.run',side_effect=build), patch('bvl.inspection.inspect',side_effect=tamper):
                with self.assertRaisesRegex(ValueError,'变化'):
                    pipeline.build(run, project.load(run))
            self.assertFalse((run/'shots/tick/scene.blend').exists())

    def test_build_only_recovery_and_required_report(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root/'input.json',dict(read_json(cli.EXAMPLE),require_approval=True))
            run=project.create(root/'input.json', root/'runs')
            def fake(cmd, **kwargs):
                Path(cmd[-2]).write_bytes(b'fixture')
            with patch.object(cli,'ROOT',root),patch('bvl.tools.version',return_value='5.2.6'), \
                    patch('bvl.tools.blender',return_value='mock'),patch('subprocess.run',side_effect=fake), \
                    patch('bvl.inspection.inspect',side_effect=[dict(passed=True),dict(passed=False,errors=['bad'])]):
                with self.assertRaisesRegex(ValueError,'bad'):
                    pipeline.build(run, project.load(run))
            with patch.object(cli,'ROOT',root),patch('bvl.tools.version',return_value='5.2.6'), \
                    patch('bvl.tools.blender',return_value='mock'),patch('subprocess.run',side_effect=fake) as proc, \
                    patch('bvl.inspection.inspect',return_value=dict(passed=True)):
                cli.main(['rebuild',run.name])
                self.assertEqual(proc.call_count,1)
                self.assertFalse((run/'mode.json').exists())
                record=run/'shots/tick/build.json'
                meta=read_json(record)
                del meta['audit_sha256']
                write_json(record,meta)
                with self.assertRaisesRegex(ValueError,'审查'):
                    pipeline.batch(run,project.load(run))

    def test_asset_drift_and_unreferenced_files(self):
        from test_assets import glb
        with TemporaryDirectory() as tmp, patch.object(cli, 'ROOT',Path(tmp)):
            root=Path(tmp)
            (root/'input.glb').write_bytes(glb())
            for key in ('lantern@1','unrelated@1'):
                cli.main(['assets','add',key,'--model',str(root/'input.glb'),'--name','lamp',
                          '--usage','test','--license','own','--source','local','--detail','medium'])
            p=project_with(example())
            write_json(root/'project.json',p)
            run=project.create(root/'project.json',root/'runs')
            self.assertFalse((run/'assets'/'unrelated@1').exists())
            p['shots'][0]['instances'][0]['detail']='close'
            with self.assertRaisesRegex(ValueError,'景别'):
                project.preflight(p,root)
            (root/'assets').rename(root/'old')
            project.load(run)
            (run/'assets'/'lantern@1'/'model.glb').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'资产'):
                project.load(run)

    def test_studio_starter_remains_approval_managed(self):
        with TemporaryDirectory() as tmp,patch.object(cli,'ROOT',Path(tmp)):
            result=cli.main(['init','demo','--template','studio'])
            p=read_json(Path(result['project']))
            self.assertIs(p['require_approval'], True)
            self.assertEqual([shot['scene'] for shot in p['shots']],['product','outdoor'])
            self.assertEqual(project.plan(p)['frames'],2)
            with self.assertRaises(ValueError):
                cli.main(['run',result['project']])
            self.assertFalse((Path(tmp)/'runs').exists())
