"""Frozen local inputs, guide lineage and preflight without network, tools or media."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bvl import generation as g
from bvl.storage import digest, write_json


class GenerationTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runs = Path(tmp.name)/'runs'
        self.source = self.runs/'inputs'
        self.source.mkdir(parents=True)
        self.ref = self.source/'reference.mp4'
        self.ref.write_bytes(b'inert video fixture')
        self.spec = dict(model='happywan', prompt='保留轮廓', reference=self.ref.name,
                         resolution='720p', estimate_fen=50, limit_fen=100)
        self.target = dict(run='example', shot='lake', first=2, last=121,
                           fps=24, width=1280, height=720)
        self.meta = dict(width=1280,height=720,frames=120,fps=24,duration=5,audio=False,
                         subtitles=False,cfr=True,sha256=digest(self.ref))
        self.env = {'BVL_REFERENCE_URL':'https://files.example.org/clip.mp4'}
        self.mock('os.environ', new=self.env)
        self.mock('subprocess.run', side_effect=AssertionError('no process'))
        self.mock('bvl.providers.build_opener', side_effect=AssertionError('no cloud'))
        self.mock('bvl.local_video._request', side_effect=AssertionError('no ComfyUI'))
        self.probe = self.mock('bvl.candidate.probe', return_value=self.meta)
        self.png = self.mock('bvl.render.valid_png', return_value=True)

    def mock(self, name, **kw):
        obj = patch(name,**kw)
        self.addCleanup(obj.stop)
        return obj.start()

    def prepare(self, **edits):
        path = self.runs/'assist'
        path.mkdir(exist_ok=True)
        self.folder = path/('try'+str(len(list(path.iterdir()))))
        self.folder.mkdir()
        return g.prepare(self.folder,{**self.spec,**edits},self.ref.parent,self.target)

    def test_probe_and_check_frozen_files_only(self):
        image = self.source/'input.png'
        image.write_bytes(b'inert picture fixture')
        self.env['BVL_IMAGE_URLS'] = '["https://files.example.org/pic.png"]'
        result = self.prepare(images=[image.name])
        self.probe.assert_called_once_with(self.folder/'reference.mp4')
        self.png.assert_called_once_with(self.folder/'image-1.png',1280,720)
        image.write_bytes(b'new original')
        g.check_inputs(self.folder,result)
        (self.folder/'image-1.png').write_bytes(b'changed copy')
        with self.assertRaises(ValueError):
            g.check_inputs(self.folder,result)

    def test_missing_resolution_is_a_validation_error(self):
        self.spec.pop('resolution')
        with self.assertRaises(ValueError):
            self.prepare()

    def test_source_must_not_traverse_linked_plan_ancestor(self):
        alias = self.runs.parent/'alias'
        try:
            alias.symlink_to(self.runs,target_is_directory=True)
        except OSError:
            self.skipTest('host does not permit symlinks')
        self.ref = alias/'inputs'/self.ref.name
        with self.assertRaises(ValueError):
            self.prepare()
        self.probe.assert_not_called()

    def guide(self, kind='clay'):
        path = self.runs/'guides'/'control'
        path.mkdir(parents=True)
        self.ref = self.ref.rename(path/self.ref.name)
        scene = self.runs/'example'/'shots'/'lake'/'scene.blend'
        scene.parent.mkdir(parents=True)
        scene.write_bytes(b'fake scene')
        job = dict(id='lake',sha256=digest(scene),frames=200,fps=24,width=1280,height=720)
        batch = self.runs/'example'/'batch.json'
        write_json(batch,dict(schema=1,run='example',blender='5.2.6',jobs=[job]))
        if kind=='depth':
            self.meta.update(fps=16,frames=81,duration=81/16)
            self.spec.update(model=g.LOCAL,endpoint='drop_boundary',estimate_fen=0,limit_fen=0)
        times = list(range(2,122)) if kind=='clay' else [min(2+i*1.5,121) for i in range(81)]
        self.manifest = path/'guide.json'
        self.record = dict(schema=1,run='example',shot='lake',kind=kind,first=2,last=121,
                           file='reference.mp4',scene_sha256=digest(scene),batch_sha256=digest(batch),
                           blender='5.2.6',source_fps=24,hold_boundary=kind=='depth',
                           times=times,inspection={'camera':'cam'},**self.meta)
        write_json(self.manifest,self.record)

    def test_guide_bound_to_attempt(self):
        self.guide()
        request = self.prepare()
        self.assertEqual(request['inputs'][0]['guide_sha256'],digest(self.manifest))
        g.check_inputs(self.folder,request)
        write_json(self.folder/'guide.json',{})
        with self.assertRaises(ValueError):
            g.check_inputs(self.folder,request)

    def test_wrong_guide_or_location_refused(self):
        self.guide()
        for field,bad in [('schema',2),('blender','5.2.7'),('run','stale'),('first',1),('last',122),
                          ('shot','other'),('file','different.mp4'),('kind','depth'),('sha256','a'*64),
                          ('batch_sha256','b'*64),('scene_sha256','c'*64),('times',[2,3]),
                          ('source_fps',25),('hold_boundary',True),('width',1920)]:
            write_json(self.manifest,{**self.record,field:bad})
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.prepare()
        self.manifest.unlink()
        with self.assertRaises(ValueError):
            self.prepare()
        self.ref = self.ref.rename(self.source/self.ref.name)
        write_json(self.source/'guide.json',self.record)
        with self.assertRaises(ValueError):
            self.prepare()

    def test_preflight_validates_cloud_and_does_not_touch_network(self):
        req = self.prepare()
        g.pre_send(req)
        with self.assertRaises(ValueError):
            g.preflight(req)
        self.env.update(DASHSCOPE_API_KEY='fixture',DASHSCOPE_WORKSPACE_ID='ws-example')
        g.preflight(req)
        req['adapter']['body']['parameters']['audio'] = True
        with self.assertRaises(ValueError):
            g.preflight(req)

    def test_local_preflight_and_depth_time_grid(self):
        self.guide('depth')
        req = self.prepare()
        g.preflight(req)
        req['adapter']['workflow']['depth']['inputs']['file'] = 'other.mp4'
        with self.assertRaises(ValueError):
            g.preflight(req)
        write_json(self.manifest,{**self.record,'hold_boundary':False})
        with self.assertRaises(ValueError):
            self.prepare()

    def test_task_id_status_and_sanitized_usage(self):
        for scope in ('cloud','local'):
            self.assertEqual(g.validate_task(scope,'task-id'),'task-id')
            for bad in ('../id','bad id','https://example.org','',None,'a'*161):
                with self.subTest(scope=scope,bad=bad), self.assertRaises(ValueError):
                    g.validate_task(scope,bad)
        with self.assertRaises(ValueError):
            g.validate_task('manual','task-id')
        self.mock('bvl.providers.status',return_value=dict(state='succeeded',url='private',
                  usage={'duration':5}))
        self.assertEqual(g.query('cloud','happywan','task-id'),
                         dict(state='succeeded',usage={'duration':5}))
        self.mock('bvl.local_video.query',return_value=dict(status='unknown',files=['private']))
        self.assertEqual(g.query('local',g.LOCAL,'task-id'),dict(state='pending'))
