"""Offline catalog tests using local fixtures and no browser."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from bvl import assets
from test_assets import glb
from test_storyboard import image


class CatalogTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.catalog = self.root/'assets'/'catalog'
        self.page = self.catalog/'index.html'
        self.parser = argparse.ArgumentParser()
        assets.register_parser(self.parser.add_subparsers(dest='action', required=True))
        self.model = self.root/'box.glb'
        self.model.write_bytes(glb())

    def cmd(self, *args):
        return assets.command(self.root, self.parser.parse_args(['assets', *map(str, args)]))

    def add(self, ref, source, *args):
        return self.cmd('add', ref, '--source', source, '--name', '测试</script><script>bad()',
                        '--license', 'own', '--usage', '演示', *args)

    def test_offline_links_escaping_and_preview_fallbacks(self):
        self.assertEqual(self.cmd('catalog')['count'], 0)
        tex = self.root/'stone.png'
        tex.write_bytes(image(bytes([1, 2, 3])))
        self.add('case@1', 'https://example.org/detail?a=1&b=2', '--model', self.model)
        self.add('case@2', 'javascript:alert(1)', '--model', self.model)
        self.add('stone@1', 'https://user:pw@example.org', '--base-color', tex)
        (self.catalog/'case@1.png').write_bytes(tex.read_bytes())
        report = self.cmd('catalog')
        self.assertEqual(report['count'], 3)
        self.assertEqual(report['page'], str(self.page))
        text = self.page.read_text()
        self.assertIn('src="case@1.png"', text)
        self.assertIn('src="../stone@1/base_color.png"', text)
        self.assertIn('href="https://example.org/detail?a=1&amp;b=2"', text)
        self.assertNotIn('href="javascript:', text)
        self.assertNotIn('href="https://user:', text)
        self.assertNotIn('<script>bad()', text)
        self.assertNotIn('src="https:', text)
        self.assertIn('script-src \'sha256-', text)
        self.assertIn('data-kind="model"', text)
        self.assertIn('data-kind="pbr"', text)

    def test_recheck_before_publication(self):
        self.add('case@1', '本地', '--model', self.model)
        self.cmd('catalog')
        old = self.page.read_bytes()
        (self.root/'assets'/'case@1'/'model.glb').write_bytes(b'bad')
        with self.assertRaises(ValueError):
            self.cmd('catalog')
        self.assertEqual(self.page.read_bytes(), old)

    def test_reject_links(self):
        self.add('case@1', '本地', '--model', self.model)
        self.catalog.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.cmd('catalog')
        self.catalog.unlink()
        self.catalog.mkdir()
        for path in [self.page, self.catalog/'case@1.png']:
            path.symlink_to(self.model)
            with self.assertRaises(ValueError):
                self.cmd('catalog')
            self.assertTrue(path.is_symlink())
            path.unlink()
        self.assertEqual(self.model.read_bytes(), glb())
