import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bvl import cli, remote


class CliTests(unittest.TestCase):
    def test_init_plan_and_validate_without_blender(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(cli, 'ROOT', Path(folder)), patch('bvl.tools.blender', side_effect=AssertionError):
                output = cli.main(['init', 'film'])
                path = Path(output['project'])
                self.assertTrue(path.is_file())
                plan = cli.main(['plan', str(path)])
                self.assertEqual(plan['id'], 'film')
                self.assertEqual(len(plan['timeline']), 2)
                with self.assertRaises(FileExistsError):
                    cli.main(['init', 'film'])

    def test_bad_id(self):
        with self.assertRaises(ValueError):
            cli.main(['status', '../runs'])

    def test_ssh_arguments_are_local_config_only(self):
        cfg = dict(host='my-win', python='D:/Blender Tools/python.exe',
                   worker='D:/Jobs/tool.pyz', blender='D:/Blender/blender.exe',
                   share='D:/Share', work='D:/Work')
        cmd = remote.command(cfg, 'test', 'f'*64)
        self.assertIn('my-win', cmd)
        self.assertIn('StrictHostKeyChecking=yes', cmd)
        self.assertIn(' -I D:/Jobs/tool.pyz test --sha256 ', cmd[-1])
        self.assertIn('"D:/Blender Tools/python.exe"', cmd[-1])
        for key, value in [('host','-oProxy'), ('work','D:/x&whoami'), ('worker','../tool'),
                           ('work','D:/run/../test'), ('share','D:/%USERNAME%')]:
            with self.assertRaises(ValueError):
                remote.command(dict(cfg, **{key: value}), 'test', 'f'*64)

    def test_bundle_runs_outside_repo(self):
        with tempfile.TemporaryDirectory() as folder:
            path = remote.bundle(Path(folder))
            help_text = subprocess.check_output([sys.executable, '-I', str(path), '--help'],
                                                cwd=folder, encoding='utf-8')
            self.assertIn('--sha256', help_text)
            self.assertNotIn('dispatch', help_text)

    def test_collect_does_not_reserve_remote_or_fail_while_pending(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(cli, 'ROOT', Path(folder)):
            root = Path(folder)/'runs'
            run = cli.project.create(cli.EXAMPLE, root)
            cli.pipeline.status(run, 'built')
            with patch('bvl.tools.mounted_share', return_value=Path(folder)), patch('bvl.pipeline.batch'):
                cmd = ['collect', run.name, '--share', folder]
                with self.assertRaises(ValueError):
                    cli.main(cmd)
                self.assertFalse((run/'mode.json').exists())
                cli.pipeline.bind(run,'remote')
                cli.pipeline.status(run, 'submitted')
                self.assertEqual(cli.main(cmd)['worker']['state'], 'no_receipt')
                self.assertEqual(cli.read_json(run/'status.json')['state'], 'submitted')

    def test_doctor_and_history(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(cli, 'ROOT', Path(folder)):
            with patch('bvl.tools.diagnostics',return_value={'blender':'5.2.6'}):
                self.assertEqual(cli.main(['doctor']), {'blender':'5.2.6'})
            root = Path(folder)/'runs'
            old = root/'test-legacy'
            old.mkdir(parents=True)
            run = cli.project.create(cli.EXAMPLE, root)
            cli.pipeline.status(run, 'built')
            self.assertEqual(cli.main(['list'])[0]['run'], run.name)
            self.assertEqual(cli.main(['list','--project','unrelated']), [])
