"""Pure provider contract tests. Keys and HTTP responses are fixtures."""
import json
from unittest import TestCase
from unittest.mock import patch, MagicMock
from bvl import providers as p


class ProviderTests(TestCase):
    def setUp(self):
        for target, value in [('bvl.providers._env', lambda key:'ws-demo' if 'WORKSPACE' in key else 'dummy-key'),
                              ('bvl.providers.build_opener', MagicMock())]:
            flag = patch(target, value)
            flag.start()
            self.addCleanup(flag.stop)
        self.opener = p.build_opener.return_value.open
        self.url = 'https://assets.example.org/movie.mp4?signature=test'

    def response(self, obj):
        self.opener.return_value.__enter__.return_value.read.return_value = json.dumps(obj).encode()

    def test_offline_and_spec_limits(self):
        with patch('bvl.providers._env', side_effect=AssertionError('no keys')):
            for name in p.MODELS:
                request = p.plan(name,'只保留运动',9,'1080p' if name!='seedance-2.5-flash' else '720P')
                self.assertTrue(request['manual'])
                self.assertEqual(request['fps'],24)
                self.assertNotIn('signature',str(request))
            self.assertEqual(p.plan('happywan','天空',3,'720p')['width'],1280)
            self.assertIsNone(p.plan('seedance-2.5','X',4,'720p','adaptive')['width'])
            for args in [('seedance-2.5',3,'720p'),('seedance-2.6',5,'480p'),
                         ('seedance-2.5-flash',5,'1080p'),('happywan',46,'720p')]:
                with self.assertRaises(ValueError):
                    p.plan(args[0],'x',*args[1:])
            with self.assertRaises(ValueError):
                p.plan('seedance-2.6','x',9,'1080p','2:1')
            with self.assertRaises(ValueError):
                p.plan('seedance-2.6-flash','x',4,'720p',images=11)
            self.assertGreaterEqual(len(p.reference_issues('seedance-2.5',768,432,16,3,440000)),2)
            self.assertEqual(p.reference_issues('happywan',1920,960,24,9,19000000),[])
            self.assertTrue(p.reference_issues('seedance-2.6',1920,960,24,1,99))
        self.opener.assert_not_called()

    def test_ark_submit_and_track(self):
        req = p.plan('seedance-2.6-flash','运动',5,'720p',images=1)
        self.response({'id':'cgt-r1'})
        self.assertEqual(p.submit(req,self.url,['https://assets.example.org/still.png']),'cgt-r1')
        wire = self.opener.call_args.args[0]
        self.assertEqual(wire.full_url,'https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks')
        body = json.loads(wire.data)
        self.assertFalse(body['generate_audio'])
        self.assertEqual(body['omni_reference_task_type'],'reference')
        self.assertEqual(len(body['content']),3)
        self.assertNotIn('signature',str(req))
        self.response({'id':'cgt-r1','status':'succeeded','content':{'video_url':self.url},
                       'usage':{'completion_tokens':123,'private':'raw'}})
        result=p.status('seedance-2.6-flash','cgt-r1')
        self.assertEqual(result,dict(state='succeeded',url=self.url,usage={'completion_tokens':123}))
        self.assertTrue(self.opener.call_args.args[0].full_url.endswith('/cgt-r1'))

    def test_ali_submit_and_track(self):
        self.response({'output':{'task_id':'job-a','task_status':'PENDING'}})
        self.assertEqual(p.submit(p.plan('happywan','运动',2,'480p'),self.url),'job-a')
        wire = self.opener.call_args.args[0]
        self.assertTrue(wire.full_url.startswith('https://ws-demo.cn-beijing.maas.aliyuncs.com/'))
        self.assertFalse(json.loads(wire.data)['parameters']['audio'])
        self.assertEqual(wire.get_header('X-dashscope-async'),'enable')
        self.assertEqual(p.status('happywan','job-a')['state'],'pending')
        self.response({'output':{'task_id':'job-a','task_status':'FAILED','message':self.url}})
        self.assertEqual(p.status('happywan','job-a'),dict(state='failed',url=None,usage={}))

    def test_no_unsafe_input_no_template_edit(self):
        for url in ('http://assets.com/file','file:///data','https://user@abc.com/x',
                    'https://localhost/x','https://127.0.0.1/x','https://[::1]/x','https://10.0.0.1/x',
                    'https://site.com:81/x','https://site.com/\r\nabc','https://storage.local/x'):
            with self.assertRaises(ValueError):
                p.url_hash(url)
        with self.assertRaises(ValueError):
            p.status('happywan','../test')
        with self.assertRaises(ValueError):
            p.submit(p.plan('happywan','test',3,'720p',images=1),self.url)
        req = p.plan('seedance-2.6','test',4,'720p')
        req['body']['generate_audio']=True
        with self.assertRaises(ValueError):
            p.submit(req,self.url)
        self.opener.assert_not_called()

    def test_fail_closed_and_no_secrets(self):
        self.opener.side_effect=OSError('dummy-key'+self.url)
        with self.assertRaises(RuntimeError) as err:
            p.submit(p.plan('happywan','test',3,'720p'),self.url)
        self.assertNotIn('dummy-key',str(err.exception))
        self.assertNotIn('signature',str(err.exception))
        self.assertEqual(self.opener.call_count,1)
        with patch('bvl.providers._env',return_value='id@other.example'):
            with self.assertRaises(ValueError):
                p.status('happywan','job-a')

    def test_mismatched_result_is_not_adopted(self):
        self.response({'id':'other','status':'succeeded','content':{'video_url':self.url}})
        with self.assertRaises(RuntimeError):
            p.status('seedance-2.5','cgt-r1')
        self.response({'output':{'task_id':'job-a','task_status':'SUCCEEDED','video_url':'file:///data'}})
        with self.assertRaises(RuntimeError):
            p.status('happywan','job-a')
