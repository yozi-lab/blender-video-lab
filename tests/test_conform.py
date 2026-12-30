"""No rendering or encoding. Inspect only fixture pixels and publication boundaries."""
from contextlib import contextmanager, nullcontext
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bvl import conform
from bvl.storage import write_json
from test_storyboard import image


class Conform(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.run = self.root/'existing'
        self.output = self.root/'exports'/'selected'
        self.project = dict(render=dict(width=32,height=16,fps=24,samples=4),audio='old.wav',
                            shots=[dict(id='a',frames=3),dict(id='b',frames=2)])
        self.clips = [
            {'shot':'b','in':2,'out':2,'first':1,'last':1,'subtitle':'乙'},
            {'shot':'a','in':2,'out':3,'first':2,'last':3,'subtitle':'甲'},
            {'shot':'b','in':1,'out':2,'first':4,'last':5,'subtitle':'乙二'}]
        for shot in self.project['shots']:
            folder=self.run/'shots'/shot['id']/'frames'
            folder.mkdir(parents=True)
            for n in range(1,shot['frames']+1):
                (folder/f'frame_{n:04d}.png').write_bytes(image(bytes([ord(shot['id']),0,n])))
        self.src=self.run/'shots/b/frames/frame_0002.png'
        self.external=self.root/'other'
        blocked = patch('subprocess.Popen', side_effect=AssertionError('No subprocess in this test'))
        blocked.start()
        self.addCleanup(blocked.stop)

    def publish(self, guard=None, mix=None):
        return conform.publish(self.run,self.project,self.clips,mix,self.output,
                               guard if guard is not None else nullcontext())

    def test_selection_subtitles_and_atomic_directory(self):
        order=[]
        original=self.src.read_bytes()
        def compose(folder,p):
            self.assertFalse(self.output.exists())
            self.assertNotIn('audio',p)
            self.assertEqual([s['subtitle'] for s in p['shots']],['乙','甲','乙二'])
            self.assertEqual([s['frames'] for s in p['shots']],[1,2,2])
            pixels=[]
            for s in p['shots']:
                seq=folder/'shots'/s['id']/'frames'
                for i in range(1,s['frames']+1):
                    pixels.append((seq/f'frame_{i:04d}.png').read_bytes())
            self.assertEqual(pixels,[image(bytes([ord(k),0,i])) for k,i in
                                     [('b',2),('a',2),('a',3),('b',1),('b',2)]])
            order.append('composed')
        @contextmanager
        def guard():
            self.assertFalse(self.output.exists())
            order.append('guard')
            yield
            self.assertEqual(list(self.output.iterdir()),[self.output/'quality.json'])
            order.append('published')
        # Never create even a placeholder MP4. Only publish a receipt sentinel.
        def transfer(work, stage):
            write_json(stage/'quality.json', {'fixture':True})
        with patch('bvl.edit.compose',side_effect=compose), \
                patch('bvl.conform._transfer',side_effect=transfer):
            result=self.publish(guard())
        self.assertEqual(result,self.output/'film.mp4')
        self.assertEqual(order,['composed','guard','published'])
        self.assertEqual(self.src.read_bytes(),original)
        self.assertEqual(self.project['audio'],'old.wav')
        with self.assertRaises(FileExistsError):
            self.publish()

    def test_rejection_rolls_back(self):
        @contextmanager
        def withdraw():
            raise ValueError('审批撤回')
            yield
        with patch('bvl.edit.compose'),patch('bvl.conform._transfer'):
            with self.assertRaisesRegex(ValueError,'审批撤回'):
                self.publish(withdraw())
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.output.parent.iterdir()))

    def test_invalid_inputs_do_not_reach_encoder(self):
        with patch('bvl.edit.compose') as encoder:
            first=self.clips[0]
            for change in [{'in':0},{'out':3},{'last':2},{'shot':'../a'},
                           {'first':True},{'speed':2},{'subtitle':None}]:
                self.clips[0]=dict(first,**change)
                with self.subTest(change=change),self.assertRaises(ValueError):
                    self.publish()
            self.clips[0]=first
            self.src.unlink()
            with self.assertRaises((FileNotFoundError,ValueError)):
                self.publish()
            self.src.write_bytes(b'broken')
            with self.assertRaises(ValueError):
                self.publish()
            self.src.rename(self.external)
            self.src.symlink_to(self.external)
            with self.assertRaises(ValueError):
                self.publish()
            encoder.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_mixed_pcm_length_is_checked_before_encoding(self):
        mix=self.root/'voice.wav'
        mix.write_bytes(b'invalid serialization')
        with patch('bvl.edit.compose') as encoder,self.assertRaises(ValueError):
            self.publish(mix=mix)
        encoder.assert_not_called()
        self.output=self.run/'forbidden'
        with self.assertRaises(ValueError):
            self.publish()

    def test_audio_copy_and_late_collision(self):
        mix=self.root/'voice.wav'
        mix.write_bytes(b'fixture')
        def check(work,p):
            self.assertEqual((work/p['audio']).read_bytes(),mix.read_bytes())
            self.assertFalse((work/p['audio']).samefile(mix))
        @contextmanager
        def race():
            self.output.mkdir()
            yield
        with patch('bvl.edit.compose',side_effect=check), patch('bvl.conform._transfer'), \
                patch('bvl.conform._check_wav') as verify, self.assertRaises(FileExistsError):
            self.publish(race(), mix)
        self.assertEqual(verify.call_args.args[1],10000)

    def test_unverified_assembly_never_reaches_publish(self):
        with patch('bvl.edit.compose'):
            with self.assertRaises((ValueError,FileNotFoundError)):
                self.publish()
        self.assertFalse(self.output.exists())
