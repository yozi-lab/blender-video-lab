import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bvl import exchange
from bvl.storage import digest, read_json, write_json


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.share, self.run, self.work = base/'share', base/'demo', base/'work'
        self.share.mkdir()
        self.jobs = []
        for shot in ['first', 'last']:
            folder = self.run/'shots'/shot
            folder.mkdir(parents=True)
            scene = folder/'scene.blend'
            scene.write_bytes(shot.encode())
            self.jobs.append(dict(id=shot, sha256=digest(scene), width=320, height=180,
                                  fps=24, frames=2, samples=1))
        self.packet = dict(schema=1, run='demo', blender='5.2.6', jobs=self.jobs)
        write_json(self.run/'batch.json', self.packet)
        self.pin = digest(self.run/'batch.json')
        self.ready = self.share/'inbox/demo.ready'
        self.output = self.share/'outbox/demo'

    def submit(self):
        return exchange.submit(self.run, self.share, self.packet)

    def worker(self):
        exchange.worker(self.share, self.work, 'demo', self.pin, 'blender', '5.2.6', 'OPTIX')

    @staticmethod
    def draw(exe, folder, job, device, report):
        frames = folder/'frames'
        frames.mkdir(exist_ok=True)
        for i in (1, 2):
            (frames/f'frame_{i:04d}.png').write_bytes(job['id'].encode())
        report(2, 2)

    @patch('bvl.exchange.render.render')
    def test_never_run_incomplete_or_changed_inputs(self, draw):
        self.assertEqual(self.submit(), self.pin)
        self.submit()
        self.ready.rename(self.share/'inbox/demo.part')
        with self.assertRaises((OSError, ValueError)):
            self.worker()
        self.submit()
        (self.ready/'last/scene.blend').write_bytes(b'corruption')
        with self.assertRaises(ValueError):
            self.worker()
        draw.assert_not_called()

    def test_manifest_rejected_before_copy(self):
        self.submit()
        self.packet['jobs'][0]['cmd'] = 'unsupported'
        write_json(self.ready/'batch.json', self.packet)
        with self.assertRaises(ValueError):
            self.worker()
        self.pin = digest(self.ready/'batch.json')
        with self.assertRaises(ValueError):
            self.worker()
        self.assertFalse((self.work/'demo/first/scene.blend').exists())

    def test_reject_links_and_overlapping_paths(self):
        (self.share/'inbox').symlink_to(self.run, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.submit()
        self.work = self.share/'cache'
        with self.assertRaises(ValueError):
            self.worker()

    @patch('bvl.exchange.render.valid_png', return_value=True)
    @patch('bvl.exchange.render.render')
    def test_recover_and_return(self, draw, valid):
        self.submit()
        draw.side_effect = RuntimeError('interruption')
        with self.assertRaises(RuntimeError):
            self.worker()
        self.assertEqual(read_json(self.output/'status.json')['state'], 'failed')
        with self.assertRaises((OSError, ValueError)):
            exchange.collect(self.run, self.share, self.packet)
        draw.side_effect = self.draw
        self.worker()
        self.assertEqual([c.args[2]['id'] for c in draw.call_args_list], ['first','first','last'])
        self.assertEqual(read_json(self.output/'status.json')['state'], 'done')
        exchange.collect(self.run, self.share, self.packet)
        exchange.collect(self.run, self.share, self.packet)
        self.assertEqual((self.run/'shots/last/frames/frame_0002.png').read_bytes(), b'last')
        (self.run/'shots/first/frames/frame_0001.png').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            exchange.collect(self.run, self.share, self.packet)

    @patch('bvl.exchange.render.valid_png', return_value=True)
    @patch('bvl.exchange.render.render')
    def test_corrupt_transfer_fails(self, draw, valid):
        self.submit()
        draw.side_effect = self.draw
        self.worker()
        (self.output/'last.ready/frames/frame_0001.png').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            exchange.collect(self.run, self.share, self.packet)
