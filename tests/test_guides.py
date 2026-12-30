"""Pure data and process doubles only. No source render, PNG or video is created."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bvl import guides
from bvl.storage import digest, read_json, write_json


class GuideTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run = self.root/'take'
        self.scene = self.run/'shots'/'lake'/'scene.blend'
        self.scene.parent.mkdir(parents=True)
        self.scene.write_bytes(b'not an actual asset')
        job = dict(id='lake',sha256=digest(self.scene),frames=216,fps=24,width=1920,height=960)
        packet = dict(jobs=[job],blender='5.2.6')
        write_json(self.run/'batch.json',packet)
        for key,kw in [('bvl.review._archive',dict(return_value=({},packet,{}))),
                       ('bvl.tools.version',dict(return_value='5.2.6')),
                       ('bvl.tools.blender',dict(return_value='mock')),
                       ('subprocess.run',dict(side_effect=AssertionError('no process')))]:
            m=patch(key,**kw)
            self.addCleanup(m.stop)
            self.proc=m.start()

    def test_depth_exact_offset_and_hold(self):
        exact=guides.samples(5,125,24,'depth',False)
        self.assertEqual((len(exact),exact[0],exact[1],exact[-1]),(81,5,6.5,125))
        grid=guides.samples(5,124,24,'depth',True)
        self.assertEqual((len(grid),grid[-2],grid[-1]),(81,123.5,124))
        self.assertEqual(guides.samples(1,20,16,'depth',True)[-2:],[20,20])
        self.assertEqual(guides.samples(4,6,30,'clay',False),[4,5,6])

    def test_invalid_requests_never_start_process(self):
        for shot,a,b,kind,name,hold in [('lake',1,120,'depth','a',False),
                                         ('lake',1,119,'depth','a',True),
                                         ('lake',1,121,'clay','../bad',False),
                                         ('lake',0,5,'depth','a',True),
                                         ('missing',1,5,'clay','a',False),
                                         ('lake',1,222,'clay','a',False),
                                         ('lake',1,21,'raw','a',False)]:
            with self.subTest(name=name),self.assertRaises(ValueError):
                guides.make(self.run,shot,a,b,kind,name,hold_boundary=hold)
        self.proc.assert_not_called()

    def test_isolation_publish_and_invariant(self):
        def fake(argv,**kwargs):
            self.assertIn('--disable-autoexec',argv)
            copied=Path(argv[argv.index('--disable-autoexec')+1])
            self.assertNotEqual(copied,self.scene)
            self.assertEqual(copied.read_bytes(),self.scene.read_bytes())
            request=read_json(Path(argv[-2]))
            self.assertEqual(request['times'][-1],216)
            write_json(Path(argv[-1]),dict(near=2,far=40))
        meta=dict(width=1920,height=960,frames=145,fps=16,audio=False,subtitles=False,sha256='digest')
        with patch('subprocess.run',side_effect=fake),patch('bvl.render.valid_png',return_value=True), \
                patch('bvl.guides._encode') as encode,patch('bvl.candidate.probe',return_value=meta):
            item=guides.make(self.run,'lake',1,216,'depth','example',hold_boundary=True)
            self.assertTrue(Path(item['manifest']).is_file())
            self.assertTrue(read_json(Path(item['manifest']))['hold_boundary'])
            self.assertEqual(item['sha256'],'digest')
            self.assertFalse((self.run/'mode.json').exists())
            with self.assertRaises(FileExistsError):
                guides.make(self.run,'lake',1,216,'depth','example',hold_boundary=True)
            encode.assert_called_once()
            meta['audio']=True
            with self.assertRaises(ValueError):
                guides.make(self.run,'lake',1,216,'depth','bad',hold_boundary=True)
            self.assertFalse((self.root/'guides'/'bad').exists())

    def test_encode_has_no_audio_and_no_overwrite(self):
        self.proc.side_effect=None
        guides._encode(self.root,self.root/'unused.mp4',16,81)
        args=self.proc.call_args.args[0]
        for flag in ['-an','-sn','-n','-nostdin']:
            self.assertIn(flag,args)
        self.assertEqual(args[args.index('-frames:v')+1],'81')
