"""Exercise first-run policy without a package manager or graphics context."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bvl import cli, tools


class FirstRun(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        scope = patch.object(cli, 'ROOT', self.root)
        scope.start()
        self.addCleanup(scope.stop)

    def test_plan_offline_without_dependencies_never_installs(self):
        with patch('bvl.tools.blender', side_effect=FileNotFoundError), \
                patch('shutil.which', return_value=None), \
                patch('subprocess.run', side_effect=AssertionError):
            result = cli.main(['setup', '--addon', 'shot-desk'])
        self.assertFalse(result['ready'])
        self.assertTrue(result['manual'] or result['downloads'])
        self.assertEqual(result['addons'], ['shot-desk'])
        self.assertEqual(result['mode'], 'local')
        self.assertEqual(list(self.root.iterdir()), [])

    def test_new_machine_package_managers_are_scoped(self):
        from bvl.setup import install_plan
        missing = {'blender', 'ffmpeg', 'ffprobe'}
        def plan(system, available):
            return install_plan(system, missing, available.__contains__)
        mac, manual = plan('Darwin', {'brew'})
        self.assertFalse(manual)
        self.assertEqual(mac, [['brew','install','--cask','blender@lts'], ['brew','install','ffmpeg']])
        win, manual = plan('Windows', {'winget'})
        self.assertFalse(manual)
        self.assertEqual(len(win), 2)
        self.assertTrue(all('--exact' in row and '--source' in row and row[0]=='winget' for row in win))
        self.assertIn('Gyan.FFmpeg', win[1])
        linux, manual = plan('Linux', {'snap','apt-get'})
        self.assertFalse(manual)
        self.assertIn('blender', linux[0])
        self.assertIn('ffmpeg', linux[1])
        self.assertEqual(plan('Other', set())[0], [])
        self.assertTrue(plan('Other', set())[1])
        self.assertEqual(install_plan('Darwin', set(), lambda _: True), ([], []))

    def test_apply_rechecks_tools_before_saving(self):
        from bvl import setup
        bad = dict(ready=False, commands=[['brew','install','ffmpeg']], manual=[], downloads=[],
                   addons=[], mode='local', missing=['ffmpeg'], issues=[])
        with patch.object(setup, 'plan', return_value=bad) as check, \
                patch('subprocess.run') as run:
            with self.assertRaises(RuntimeError):
                cli.main(['setup','--apply'])
        self.assertGreaterEqual(check.call_count, 2)
        self.assertEqual(run.call_count, 1)
        self.assertNotIn('shell', run.call_args.kwargs)
        self.assertFalse((self.root/'.local/hardware.json').exists())

    def test_hardware_save_and_forget_do_not_touch_other_files(self):
        from bvl import hardware
        profile = dict(schema=1, system='Darwin', cpu='Test', memory_gib=16, logical_cpus=8,
                       cycles=[{'backend':'METAL','name':'GPU'}])
        with patch.object(hardware, 'inspect', return_value=profile):
            self.assertEqual(cli.main(['hardware']), profile)
            self.assertFalse((self.root/'.local').exists())
            cli.main(['hardware','--save'])
            path = self.root/'.local/hardware.json'
            self.assertEqual(json.loads(path.read_bytes()), profile)
            sibling = self.root/'.local/other.json'
            sibling.write_bytes(b'unchanged')
            cli.main(['hardware','--clear'])
            cli.main(['hardware','--clear'])
            self.assertFalse(path.exists())
            self.assertEqual(sibling.read_bytes(), b'unchanged')

    def test_profile_does_not_follow_symlink(self):
        from bvl import hardware
        data = self.root/'private'
        data.mkdir()
        try:
            (self.root/'.local').symlink_to(data, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        with patch.object(hardware, 'inspect', return_value={'schema':1}):
            with self.assertRaises(ValueError):
                cli.main(['hardware', '--save'])
            with self.assertRaises(ValueError):
                cli.main(['hardware', '--clear'])
        self.assertEqual(list(data.iterdir()), [])

    def test_cycles_probe_only_keeps_device_name_and_backend(self):
        from bvl import hardware
        devices = [dict(name='RTX', type='OPTIX', id='secret', host='host'),
                   dict(name='RTX', type='CUDA'), dict(name='malformed',type='BAD')]
        result = hardware.sanitize_devices(devices)
        self.assertEqual(result, [{'name':'RTX','backend':'OPTIX'}, {'name':'RTX','backend':'CUDA'}])
        self.assertEqual(hardware.recommend(result), 'OPTIX')
        self.assertEqual(hardware.recommend([]), 'CPU')

    def test_gpu_probe_failure_still_reports_cpu(self):
        from bvl import hardware
        with patch.object(hardware, 'probe', side_effect=subprocess.TimeoutExpired('blender',1)), \
                patch('platform.node', side_effect=AssertionError):
            report = hardware.inspect(self.root)
        self.assertEqual(report['recommended_device'], 'CPU')
        self.assertEqual(report['probe'], 'unavailable')
        for field in ('hostname','username','serial','address','ip','env','paths'):
            self.assertNotIn(field, report)
        self.assertNotIn(str(self.root), json.dumps(report))

    def test_windows_standard_install_sort_by_version(self):
        for version in ('5.2', '5.10'):
            exe = self.root/'Blender Foundation'/('Blender '+version)/'blender.exe'
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b'fake')
            exe.chmod(0o755)
        with patch.dict(os.environ, {'ProgramFiles':str(self.root)}, clear=True), \
                patch('platform.system', return_value='Windows'), patch('shutil.which', return_value=None), \
                patch.object(tools, 'ROOT', self.root):
            self.assertEqual(tools.blender(), str(exe))

    def test_explicit_bad_path_does_not_fall_back(self):
        with patch.dict(os.environ, {'BLENDER_BIN': str(self.root/'missing')}):
            with self.assertRaises(FileNotFoundError):
                tools.blender()

    def test_devices_and_pinned_resume(self):
        from bvl import render
        for key in ('CPU','METAL','CUDA','OPTIX','HIP','ONEAPI'):
            self.assertIn(key, render.DEVICES)
            self.assertEqual(cli.parser().parse_args(['render','job','--device',key]).device, key)
        self.assertEqual(render.resolve_device(None, {'mode':'HIP'}), 'HIP')
        self.assertEqual(render.resolve_device(None, {}), 'CPU')
        self.assertRaises(ValueError, render.resolve_device, None, {'mode':'remote'})
        self.assertRaises(ValueError, render.resolve_device, 'CUDA', {'mode':'HIP'})

    def test_addon_selection_is_closed(self):
        with self.assertRaises(SystemExit), patch('sys.stderr'):
            cli.parser().parse_args(['setup', '--addon', '../../other.py'])

    def test_studio_files_are_bound_to_reviewed_sources(self):
        from bvl import studio
        with patch.object(studio, 'check') as check:
            receipt = studio.install(self.root, ['shot-desk','rigify'])
            self.assertEqual(check.call_count, 1)
            self.assertEqual(receipt['addons'], ['shot-desk','rigify'])
            source = next((self.root/'.local').rglob('bvl_shot_desk.py'))
            source.write_bytes(b'unreviewed')
            with self.assertRaises(ValueError):
                studio.installed(self.root)
            self.assertEqual(check.call_count, 1)

    def test_failed_addon_never_replaces_good_selection(self):
        from bvl import studio
        with patch.object(studio,'check'):
            first = studio.install(self.root, ['shot-desk'])
        with patch.object(studio,'check',side_effect=RuntimeError('rejected')):
            self.assertRaises(RuntimeError, studio.install, self.root, ['rigify'])
        self.assertEqual(studio.installed(self.root), first)

    def test_starter_plan_is_small_and_has_no_external_inputs(self):
        from bvl import project
        sample = project.source(cli.DEMO)
        result = project.preflight(sample, self.root)
        self.assertLessEqual(result['frames'], 36)
        self.assertFalse(project.asset_refs(sample))
        self.assertEqual(len(result['timeline']), 2)
        self.assertNotIn('audio', sample)
