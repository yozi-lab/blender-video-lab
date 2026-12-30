"""Exercise the shipped Studio panel and local profile in a clean, non-ASCII workspace."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from bvl import hardware, studio, tools
from bvl.storage import read_json


class FreshInstall(TestCase):
    def test_addons_offline_and_profile(self):
        tools.diagnostics()
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()/'Film 影片'
            root.mkdir()
            names = ['shot-desk', 'node-wrangler', 'rigify']
            receipt = studio.install(root, names)
            self.assertEqual(studio.installed(root), receipt)
            studio.check(root, receipt)
            result = hardware.command(root, save=True)
            self.assertEqual(result, read_json(root/'.local/hardware.json'))
            self.assertEqual(result['probe'], 'enumerated')
            self.assertEqual(result['default_device'], 'CPU')
            self.assertNotIn(str(root), str(result))
            hardware.command(root, clear=True)
            self.assertFalse((root/'.local/hardware.json').exists())
            self.assertEqual(studio.installed(root), receipt)
