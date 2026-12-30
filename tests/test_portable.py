"""Installation receipts, security boundaries and isolated package extraction."""
from io import BytesIO
from pathlib import Path
import hashlib
import json
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from bvl import cli, tools


class Portable(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        self.patch = patch.object(cli, 'ROOT', self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_plan_never_runs_or_writes(self):
        with patch('platform.system',return_value='Windows'), patch('platform.machine',return_value='AMD64'), \
                patch.object(tools, 'inventory',return_value=({},['blender','ffmpeg','ffprobe'],[])), \
                patch('subprocess.run',side_effect=AssertionError):
            plan = cli.main(['setup','--portable'])
        self.assertEqual(plan['commands'], [])
        self.assertFalse(plan['manual'])
        self.assertEqual([p['name'] for p in plan['downloads']], ['blender','ffmpeg'])
        for p in plan['downloads']:
            self.assertTrue(p['url'].startswith('https://'))
            self.assertEqual(len(p['sha256']),64)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_pins_are_per_architecture(self):
        from bvl import portable
        self.assertIsNone(portable.package('Linux','armv7','blender'))
        self.assertIsNone(portable.package('Darwin','arm64','ffmpeg'))
        for arch in ('AMD64','arm64'):
            self.assertTrue(portable.package('Windows',arch,'blender')['url'].endswith('.zip'))
        self.assertIn('linux-x64.tar.xz', portable.package('Linux','x86_64','blender')['url'])

    def test_staged_zip_and_reinstall(self):
        from bvl import portable
        data = BytesIO()
        with ZipFile(data,'w') as z:
            z.writestr('blender-5.2.6-windows-x64/blender.exe', b'program')
        spec = portable.package('Windows','AMD64','blender')
        spec['sha256'] = hashlib.sha256(data.getvalue()).hexdigest()
        data.seek(0)
        with patch.object(portable,'download',side_effect=lambda pkg,path: path.write_bytes(data.getvalue())) as fetch:
            portable.install(self.root, spec)
            portable.install(self.root, spec)
            self.assertEqual(fetch.call_count, 1)
        with patch.object(portable, 'package', return_value=spec):
            installed = portable.executable(self.root, 'blender', system='Windows', machine='AMD64')
        self.assertEqual(installed.read_bytes(), b'program')
        with self.assertRaises(ValueError):  # The real publisher pin differs from this fixture.
            portable.executable(self.root, 'blender', system='Windows', machine='AMD64')

    def test_checksum_failure_never_extracts(self):
        from bvl import portable
        spec = portable.package('Windows','AMD64','ffmpeg')
        with patch.object(portable,'download',side_effect=lambda pkg,path:path.write_bytes(b'wrong')), \
                patch.object(portable,'unpack',side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError,'SHA-256'):
                portable.install(self.root, spec)
        self.assertIsNone(portable.executable(self.root,'ffmpeg',system='Windows',machine='AMD64'))

    def test_failed_download_keeps_old_install(self):
        from bvl import portable
        spec = portable.package('Windows','AMD64','blender')
        with patch.object(portable,'download',side_effect=OSError('offline')):
            with self.assertRaises(OSError):
                portable.install(self.root, spec)
        self.assertFalse(list(self.root.rglob('*.zip')))

    def test_windows_cim_values_are_whitelisted(self):
        from bvl import hardware
        with patch.dict(os.environ, {'SystemRoot':'C:/Windows'}), \
                patch.object(tools,'output',return_value=json.dumps({
                    'cpu':'A CPU', 'gpu':['An adapter'], 'memory':2**35, 'SerialNumber':'not-for-export'
                })) as query:
            result = hardware._system_info('Windows')
        self.assertEqual(result,('A CPU',2**35,['An adapter']))
        self.assertNotIn('SerialNumber', str(query.call_args))
        self.assertIn('-NoProfile',query.call_args.args)

    def test_no_auto_install_on_cancel(self):
        from bvl import setup
        with patch.object(tools,'inventory',return_value=({}, [], [])), \
                patch('builtins.input', side_effect=['y', 'n']), patch('sys.stdout'), \
                patch.object(setup,'apply',side_effect=AssertionError):
            cli.main(['start'])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_portable_can_coexist_with_an_older_system_blender(self):
        with patch('platform.system',return_value='Linux'), patch('platform.machine',return_value='x86_64'), \
                patch.dict(os.environ,{},clear=True), patch.object(tools,'version',return_value='4.2.1'), \
                patch('shutil.which', return_value='/usr/bin/tool'), \
                patch.object(tools,'output',side_effect=['ffmpeg version 6.0','libx264','ffprobe version 6.0']):
            result = cli.main(['setup','--portable'])
        self.assertFalse(result['ready'])
        self.assertFalse(result['issues'])
        self.assertEqual(result['tools']['blender'],'4.2.1')
        self.assertEqual([d['name'] for d in result['downloads']],['blender'])
        self.assertFalse(result['commands'])

    def test_forget_does_not_require_a_working_ffmpeg(self):
        folder = self.root/'.local'
        folder.mkdir()
        profile = folder/'hardware.json'
        profile.write_bytes(b'{}')
        with patch.dict(os.environ,{'BVL_FFMPEG_DIR':str(self.root/'missing')}), \
                patch('sys.argv',['bvl','hardware','--clear']), patch('sys.stdout'):
            cli.entry()
        self.assertFalse(profile.exists())
