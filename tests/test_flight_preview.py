from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bvl.cli import parser
from bvl.flight_preview import _files, _verify_inputs, preview
from bvl.storage import digest, read_json, write_json


class Preview(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.work = self.root/'flights'/'air'
        self.work.mkdir(parents=True)
        self.out = self.work/'preview'

    def test_cli(self):
        args = parser().parse_args(['flight','air','--preview','air-review'])
        self.assertEqual((args.name,args.preview,args.check),('air','air-review',False))

    def test_changed_source(self):
        keys = ('scene.blend','plan.json','track.json','travel.json','clearance.json')
        for k in keys:
            (self.work/k).touch()
        write_json(self.work/'build.json',dict(files={k:digest(self.work/k) for k in keys}))
        (self.work/'scene.blend').write_bytes(b'new')
        with self.assertRaisesRegex(ValueError,'航线'):
            _verify_inputs(self.root,self.work,'air')

    def test_check_does_not_rerender(self):
        frames = self.out/'frames'
        frames.mkdir(parents=True)
        for name in ('level.mp4','bank.mp4','pair.mp4'):
            (self.out/name).touch()
        write_json(self.out/'roll.json',dict(status='unverified',max_error_deg=None,frames=[]))
        for f in (1,2):
            (frames/f'frame_{f:04d}.png').touch()
        binding = dict(study='air')
        write_json(self.out/'receipt.json',dict(inputs=binding,files=_files(self.out,1)))
        with patch('bvl.flight_preview._verify_inputs',return_value=({'frames':1},[],binding)):
            self.assertEqual(preview(self.root,self.work,None)['roll'],'unverified')
            with self.assertRaises(FileExistsError):
                preview(self.root,self.work,'air')
            (frames/'frame_0001.png').write_bytes(b'new')
            with self.assertRaisesRegex(ValueError,'已变动'):
                preview(self.root,self.work,None)
