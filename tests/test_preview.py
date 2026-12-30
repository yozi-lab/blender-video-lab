"""Real tiny PNGs and stubbed Blender calls only; never encode a movie."""
import tempfile
import struct
import zlib
import unittest
from pathlib import Path
from unittest.mock import patch

from bvl import cli, pipeline, project
from bvl.storage import read_json, write_json
from test_storyboard import image
from test_render import chunk


def proof_image():
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB',64,32,8,2,0,0,0))
            + chunk(b'IDAT',zlib.compress(bytes(193*32))) + chunk(b'IEND',b''))


class PreviewTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.runs = self.root/'runs'
        p = read_json(cli.EXAMPLE)
        p.update(require_approval=True, render=dict(width=64, height=32, fps=16, samples=4))
        for i,s in enumerate(p['shots']):
            s['frames'] = [3,2][i]
        self.p = p
        self.source = self.root/'job.json'
        write_json(self.source,p)
        self.run = project.create(self.source, self.runs)
        self.name = self.run.name
        for mod, kw in [('bvl.cli.ROOT',dict(new=self.root)), ('bvl.tools.version',dict(return_value='5.2.6')),
                        ('bvl.tools.blender',dict(return_value='fake')),
                        ('subprocess.run',dict(side_effect=AssertionError('unexpected process')))]:
            mock = patch(mod,**kw)
            mock.start()
            self.addCleanup(mock.stop)
        with patch('bvl.inspection.inspect',return_value={'passed':True}), \
                patch('subprocess.run',side_effect=lambda cmd,**kw:Path(cmd[-2]).write_bytes(b'fixture')):
            pipeline.build(self.run,p)

    def preview(self, name='sample'):
        def draft(run,job,dest,w,h,samples):
            self.assertEqual((w,h,samples),(32,16,2))
            for n in range(1,job['frames']+1):
                (dest/f'frame_{n:04d}.png').write_bytes(image(bytes([1,2,n])))
        def proof(blender,folder,job,device,progress,numbers):
            write_json(folder/'render.json',dict(job,device=device))
            frames = folder/'frames'
            frames.mkdir(exist_ok=True)
            for n in numbers:
                (frames/f'frame_{n:04d}.png').write_bytes(proof_image())
        with patch('bvl.draft.render_frames',side_effect=draft), patch('bvl.render.render',side_effect=proof):
            return cli.main(['preview',self.name,'--draft','--name',name])

    def status(self):
        return cli.main(['approval',self.name])

    def decide(self,stage,choice='approve',token=None):
        return cli.main(['approval',self.name,'--stage',stage,'--decision',choice,
                         '--token',token or self.status()['token'],'--note','本地测试'])

    def test_exact_order_disallow_replay_reject_and_renew(self):
        self.preview()
        self.assertFalse((self.run/'mode.json').exists())
        self.assertFalse((self.run/'shots/tick/frames').exists())
        self.assertFalse(self.status()['ready'])
        with self.assertRaises(ValueError):
            self.decide('motion')
        first = self.status()['token']
        self.decide('visual')
        with self.assertRaisesRegex(ValueError,'过期'):
            self.decide('motion',token=first)
        self.assertTrue(self.decide('motion')['ready'])
        with patch('bvl.render.render') as draw:
            cli.main(['render', self.name, '--shot','tick'])
            draw.assert_called_once()
        self.assertFalse(self.decide('motion','reject')['ready'])
        with self.assertRaisesRegex(ValueError,'审批'):
            cli.main(['render',self.name])
        self.decide('motion')
        self.decide('visual','reject')
        with self.assertRaises(ValueError):
            self.decide('motion')
        self.decide('visual')
        self.assertFalse(self.status()['ready'])
        self.decide('motion')
        self.preview('new-take')
        self.assertFalse(self.status()['ready'])

    def test_protected_outputs_and_recheck_before_dispatch(self):
        info=self.preview()
        page=Path(info['page'])
        self.assertTrue(page.is_file())
        self.assertEqual(len(list(page.parent.rglob('*.png'))),5)
        self.assertFalse(list(page.parent.rglob('*.mp4')))
        self.assertTrue(cli.main(['preview-check','sample'])['verified'])
        with self.assertRaises(FileExistsError):
            self.preview()
        self.decide('visual')
        self.decide('motion')
        (page.parent/'p01/frame_000003.png').write_bytes(image(bytes([4,5,6])))
        with patch('bvl.tools.mounted_share',side_effect=AssertionError('no SMB')):
            with self.assertRaisesRegex(ValueError,'审批'):
                cli.main(['dispatch', self.name, '--share','unused'])
        with self.assertRaises(ValueError):
            cli.main(['preview-check','sample'])

    def test_approval_must_bind_proofs_and_complete_run(self):
        self.preview()
        self.decide('visual')
        self.decide('motion')
        (self.run/'proofs/CPU/tick/frames/frame_0001.png').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'审批'):
            cli.main(['render', self.name])

    def test_archive_cannot_enable_rendering(self):
        with self.assertRaises(ValueError):
            cli.main(['preview',self.name,'--name','empty'])
        self.assertFalse((self.runs/'previews'/'empty').exists())
        self.assertFalse(self.status()['ready'])
        with self.assertRaises(ValueError):
            self.decide('visual',token='0'*64)

    def test_withdraw_while_copying_stops_ready(self):
        self.preview()
        self.decide('visual')
        self.decide('motion')
        share = self.root/'share'
        share.mkdir()
        from bvl import exchange
        real_copy = exchange.copy_checked
        def withdraw(src, *a, **kw):
            real_copy(src,*a,**kw)
            if src.name == 'batch.json':
                self.decide('motion','reject')
        with patch('bvl.tools.mounted_share',return_value=share), patch('bvl.exchange.copy_checked',side_effect=withdraw):
            with self.assertRaisesRegex(ValueError,'审批'):
                cli.main(['submit',self.name,'--share',str(share)])
        self.assertFalse((share/'inbox'/(self.name+'.ready')).exists())
        self.assertFalse((self.run/'mode.json').exists())

    def test_archive_is_not_a_request_and_checks_linked_review(self):
        from bvl import review
        from bvl.storage import digest
        for s in self.p['shots']:
            folder=self.run/'shots'/s['id']
            (folder/'frames').mkdir()
            for i in range(1,s['frames']+1):
                (folder/'frames'/f'frame_{i:04d}.png').write_bytes(proof_image())
            write_json(folder/'render.json',dict(self.p['render'], device='CPU',frames=s['frames'],
                        sha256=digest(folder/'scene.blend')))
        pipeline.bind(self.run,'CPU')
        source = review.publish(self.runs,[self.name],'original',{}, {})
        def scale(run,job,dest,first,w,h):
            for i in range(first,first+job['frames']):
                (dest/f'frame_{i:06d}.png').write_bytes(image(bytes([i,0,0])))
        with patch('bvl.preview._scale_shot',side_effect=scale):
            args=['preview',self.name,'--name','prior','--review','original']
            cli.main(args)
        result=cli.main(['preview-check','prior'])
        self.assertTrue(result['simulation'][self.name]['both'])
        self.assertFalse(result['simulation'][self.name]['after_rejection'])
        self.assertFalse((self.run/'decisions').exists())
        self.assertFalse(self.status()['ready'])
        Path(source['page']).write_text('changed')
        with self.assertRaisesRegex(ValueError,'审片'):
            cli.main(['preview-check','prior'])

    def test_positive_publication_and_revoked_finish(self):
        self.preview()
        self.decide('visual')
        self.decide('motion')
        share=self.root/'share'
        share.mkdir()
        with patch('bvl.tools.mounted_share',return_value=share):
            result=cli.main(['submit',self.name,'--share',str(share)])
        self.assertEqual(result['state'],'submitted')
        self.assertTrue((share/'inbox'/(self.name+'.ready')/'batch.json').exists())
        def fake_encode(*args):
            self.decide('motion','reject')
        with patch('bvl.pipeline._check_frames'), patch('bvl.edit._encode',side_effect=fake_encode), \
                patch('bvl.edit.verify',return_value={}), patch('bvl.edit.digest',return_value='x'), \
                patch('bvl.edit.os.link') as publish:
            with self.assertRaisesRegex(ValueError,'审批'):
                cli.main(['finish',self.name])
            publish.assert_not_called()
        self.assertFalse((self.run/'quality.json').exists())
        self.assertFalse((self.run/'film.mp4').exists())
