"""Opt-in real CPU integration. No SSH, real network shares or persistent state."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest
from unittest.mock import patch
import wave

from bvl import cli, project, tools
from bvl.storage import digest, write_json


class RenderIntegration(unittest.TestCase):
    def test_proof_to_packaged_worker(self):
        with TemporaryDirectory() as folder, patch.object(cli, 'ROOT', Path(folder)):
            source = Path(folder)/'project.json'
            p = project.source(cli.EXAMPLE)
            p['render'].update(width=320, height=180, fps=12, samples=1)
            p['shots'][0]['frames'], p['shots'][1]['frames'] = 2, 3
            p['audio'] = 'mix.wav'
            with wave.open(str(source.with_name('mix.wav')), 'wb') as audio:
                audio.setparams((1, 2, 8000, 0, 'NONE', ''))
                audio.writeframes(bytes(3200))
            write_json(source, p)
            share = Path(folder)/'share'
            share.mkdir()
            key = cli.main(['build', str(source)])['run']
            sheet = cli.main(['render', key, '--proof'])['board']
            self.assertEqual(Path(sheet).read_text().count('data:image/png'), 2)
            worker = cli.main(['bundle'])['worker']
            with patch.object(tools, 'mounted_share', return_value=share):
                pin = cli.main(['submit', key, '--share', str(share)])['sha256']
                work = Path(folder)/'work'
                cmd = [sys.executable, '-I', worker, key, '--sha256', pin, '--device', 'CPU',
                       '--share', str(share), '--work', str(work), '--blender', tools.blender()]
                subprocess.run(cmd, check=True, cwd=folder)
                result = cli.main(['collect', key, '--share', str(share)])
                self.assertEqual(Path(sheet).read_text().count('data:image/png'), 5)
                self.assertEqual(result['quality']['frames'], 5)
                self.assertTrue(result['quality']['audio'] and result['quality']['subtitles'])
                self.assertEqual(cli.main(['verify', key])['sha256'], digest(Path(result['film'])))
                self.assertEqual(cli.main(['finish', key])['quality'], result['quality'])

    def test_cpu_repair(self):
        with TemporaryDirectory() as folder, patch.object(cli, 'ROOT', Path(folder)):
            source = Path(folder)/'project.json'
            p = project.source(cli.EXAMPLE)
            p['render'].update(width=320, height=180, fps=12, samples=1)
            p['shots'] = [dict(p['shots'][0], frames=3)]
            write_json(source, p)
            key = cli.main(['build', str(source)])['run']
            cli.main(['render', key, '--shot', 'tick'])
            frames = Path(folder)/'runs'/key/'shots/tick/frames'
            good = frames/'frame_0002.png'
            stamp = good.stat().st_mtime_ns
            (frames/'frame_0001.png').unlink()
            (frames/'frame_0003.png').write_bytes(b'bad')
            result = cli.main(['resume', key])
            self.assertEqual(good.stat().st_mtime_ns, stamp)
            self.assertEqual(result['quality']['frames'], 3)
