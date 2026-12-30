"""The installable CLI must load every command in a clean checkout."""
import contextlib
import io
from unittest import TestCase
from bvl import cli


class Commands(TestCase):
    def test_help_and_standalone_subcommands(self):
        for name in ('critique','parts','live','meshgen'):
            with self.subTest(command=name):
                out=io.StringIO()
                with contextlib.redirect_stdout(out),contextlib.redirect_stderr(out),self.assertRaises(SystemExit) as stop:
                    cli.main([name,'--help'])
                self.assertEqual(stop.exception.code,0,out.getvalue())
                self.assertIn(name,out.getvalue())
