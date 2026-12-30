"""Approval is checked before production-side effects. No real Blender or network."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bvl import cli, pipeline, project
from bvl.storage import read_json, write_json


class ApprovalPaths(TestCase):
    def setUp(self):
        area = TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.runs = self.root / 'runs'
        self.source = self.root / 'input.json'
        self.data = read_json(cli.EXAMPLE)
        self.data['require_approval'] = True
        self.mock('bvl.cli.ROOT', new=self.root)
        self.version = self.mock('bvl.tools.version', return_value='5.2.6')
        self.mock('bvl.tools.blender', return_value='mock-blender')
        self.draw = self.mock('bvl.render.render')
        self.compose = self.mock('bvl.edit.compose')
        self.execute = self.mock('subprocess.run', side_effect=AssertionError('process'))
        self.mount = self.mock('bvl.tools.mounted_share', side_effect=AssertionError('SMB'))
        self.publish = self.mock('bvl.exchange.submit', side_effect=AssertionError('publish'))
        self.command = self.mock('bvl.remote.command', side_effect=AssertionError('SSH'))

    def mock(self, *args, **kwargs):
        patcher = patch(*args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def build(self):
        write_json(self.source, self.data)
        run = project.create(self.source, self.runs)

        def fake_scene(argv, **kwargs):
            self.assertIn('--disable-autoexec', argv)
            Path(argv[-2]).write_bytes(b'BLENDER fixture')

        with patch('bvl.inspection.inspect', return_value={'passed':True}), \
                patch('subprocess.run', side_effect=fake_scene):
            pipeline.build(run, project.load(run))
        self.version.reset_mock()
        return run

    def assert_blocked(self, args):
        with self.assertRaisesRegex(ValueError, '审批'):
            cli.main(args)
        for operation in (self.version, self.draw, self.compose, self.execute,
                          self.mount, self.publish, self.command):
            operation.assert_not_called()
        self.assertFalse(list(self.runs.glob('*/mode.json')))
        self.assertFalse(list(self.runs.glob('*/shots/*/frames')))

    def test_no_one_step_run_without_approval(self):
        write_json(self.source, self.data)
        self.assert_blocked(['run', str(self.source)])
        self.assertFalse(list(self.runs.glob('*/project.json')))

    def test_resume_does_not_build_an_unapproved_run(self):
        write_json(self.source, self.data)
        run = project.create(self.source, self.runs)
        self.assert_blocked(['resume', run.name])
        self.assertFalse((run/'builder.json').exists())

    def test_built_batch_without_approval_stops_all_production_paths(self):
        run = self.build()
        for args in (['resume', run.name], ['render', run.name],
                     ['render', run.name, '--shot', 'tick', '--device', 'OPTIX'],
                     ['submit', run.name, '--share', str(self.root)],
                     ['dispatch', run.name, '--share', str(self.root)],
                     ['finish', run.name]):
            with self.subTest(action=args):
                self.assert_blocked(args)

    def test_proof_remains_open_and_separate(self):
        run = self.build()
        cli.main(['render', run.name, '--shot', 'tick', '--proof', '--keyframes'])
        self.draw.assert_called_once()
        self.assertEqual(self.draw.call_args.args[1], run/'proofs/CPU/tick')
        self.assertEqual(self.draw.call_args.kwargs['numbers'], [1, 10, 20])
        self.assertFalse((run/'mode.json').exists())
        self.assertFalse((run/'shots/tick/frames').exists())

    def test_verify_existing_delivery_does_not_require_another_approval(self):
        run = self.build()
        with patch('bvl.pipeline.verify', return_value={'frames': 48}) as verify:
            self.assertEqual(cli.main(['verify', run.name]), {'frames': 48})
            verify.assert_called_once_with(run, self.data)
        self.assertFalse((run/'mode.json').exists())
        self.execute.assert_not_called()

    def test_collect_can_recover_results_but_cannot_publish(self):
        run = self.build()
        pipeline.bind(run, 'remote')
        self.mount.side_effect = None
        self.mount.return_value = self.root
        worker = dict(state='done', device='OPTIX')
        with patch('bvl.exchange.remote_status', return_value=worker), \
                patch('bvl.exchange.collect') as collect:
            result = cli.main(['collect', run.name, '--share', str(self.root)])
        collect.assert_called_once_with(run, self.root, read_json(run/'batch.json'))
        self.assertEqual(result['state'], 'pending_approval')
        self.assertEqual(read_json(run/'mode.json')['mode'], 'remote')
        self.assertFalse((run/'film.mp4').exists())
        self.compose.assert_not_called()
        self.execute.assert_not_called()
        self.command.assert_not_called()
        self.publish.assert_not_called()

    def test_preexisting_and_explicitly_unmanaged_projects(self):
        for flag in (None, False):
            with self.subTest(flag=flag):
                if flag is None:
                    del self.data['require_approval']
                else:
                    self.data['require_approval'] = flag
                run = self.build()
                self.draw.reset_mock()
                cli.main(['render', run.name, '--shot', 'tick'])
                self.draw.assert_called_once()
                self.assertEqual(self.draw.call_args.args[1], run/'shots/tick')
                self.assertEqual(read_json(run/'mode.json')['mode'], 'CPU')

    def test_policy_requires_a_boolean(self):
        for invalid in (None, 0, 1, 'false', 'true', [], {}):
            with self.subTest(flag=invalid), self.assertRaises(ValueError):
                project.plan(dict(self.data, require_approval=invalid))

    def test_opt_in_before_initial_build(self):
        result = cli.main(['init','feature-demo','--require-approval'])
        path = Path(result['project'])
        self.assertIs(read_json(path)['require_approval'],True)
        self.assertIs(cli.main(['plan',str(path)])['require_approval'],True)
        self.assert_blocked(['run',str(path)])
        legacy=Path(cli.main(['init','old-style'])['project'])
        self.assertNotIn('require_approval',read_json(legacy))
