"""Static asset thumbnail contract. The Blender process is always a fake."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bvl import assets
from test_assets import glb
from test_storyboard import image


class SwatchTests(TestCase):
    def setUp(self):
        data = TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.root = Path(data.name)
        self.folder = self.root/'assets'/'catalog'
        self.parser = argparse.ArgumentParser()
        assets.register_parser(self.parser.add_subparsers(dest='action', required=True))
        for alias, path, option, blob in [('wood@1', 'wood.png', '--base-color', image(bytes([1,2,3]))),
                                          ('sky@1', 'sky.hdr', '--hdri', b'#?RADIANCE\n'),
                                          ('box@1', 'box.glb', '--model', glb())]:
            (self.root/path).write_bytes(blob)
            self.cmd('add', alias, '--source','own','--name',alias,'--license','own','--usage','study',
                     option, str(self.root/path))
        for target, value in [('bvl.tools.blender','fake'), ('subprocess.run', None)]:
            stub = patch(target,return_value=value)
            self.addCleanup(stub.stop)
            self.launch = stub.start()

    def cmd(self, *args):
        return assets.command(self.root, self.parser.parse_args(['assets', *args]))

    def fake(self, args, **kwargs):
        self.assertTrue(kwargs['check'])
        for flag in ('--factory-startup','--disable-autoexec','--python-exit-code'):
            self.assertIn(flag,args)
        self.assertNotIn('-a',args)
        root, folder, *refs = args[args.index('--')+1:]
        self.assertEqual(Path(root), self.root)
        self.assertEqual(Path(folder).parent,self.folder)
        for ref in refs:
            (Path(folder)/(ref+'.png')).write_bytes(b'preview')

    def test_explicit_only(self):
        self.launch.side_effect = self.fake
        with patch('bvl.render.valid_png',return_value=True) as check:
            out = self.cmd('swatch','wood@1','sky@1')
            self.assertEqual(len(out['images']),2)
            self.assertEqual(check.call_args.args[-2:], (560,315))
        self.assertEqual((self.folder/'sky@1.png').read_bytes(),b'preview')
        with self.assertRaises(FileExistsError):
            self.cmd('swatch','wood@1')
        self.launch.assert_called_once()

    def test_model_links_and_bad_asset_refused(self):
        self.folder.mkdir()
        for ref in ['box@1','../escape@1']:
            with self.assertRaises(ValueError):
                self.cmd('swatch', 'wood@1',ref)
        (self.folder/'wood@1.png').symlink_to(self.root/'wood.png')
        with self.assertRaises(ValueError):
            self.cmd('swatch', 'wood@1')
        (self.root/'assets'/'sky@1'/'hdri.hdr').write_bytes(b'damaged')
        with self.assertRaises(ValueError):
            self.cmd('swatch', 'sky@1')
        self.launch.assert_not_called()

    def test_no_bad_outputs_published(self):
        for effect in (self.fake, subprocess.CalledProcessError(1,'fake')):
            self.launch.side_effect=effect
            with self.assertRaises((RuntimeError, ValueError)):
                self.cmd('swatch','sky@1')
            self.assertFalse((self.folder/'sky@1.png').exists())
