"""Only temporary fixture data. No Blender or external asset service."""
import argparse
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from unittest import TestCase

from bvl import assets
from bvl.storage import digest, read_json, write_json
from test_storyboard import image


def glb(**extra):
    doc = dict(asset={'version': '2.0'}, buffers=[{'byteLength': 4}], **extra)
    raw = json.dumps(doc).encode()
    raw += b' ' * (-len(raw) % 4)
    return (struct.pack('<4sIII4s', b'glTF', 2, 32 + len(raw), len(raw), b'JSON')
            + raw + struct.pack('<I4s', 4, b'BIN\0') + b'data')


class AssetsTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run = self.root/'run'
        self.run.mkdir()
        self.model = self.root/'sample.glb'
        self.model.write_bytes(glb())
        self.tex = self.root/'sample.png'
        self.tex.write_bytes(image(bytes([1, 2, 3])))
        self.parser = argparse.ArgumentParser()
        assets.register_parser(self.parser.add_subparsers(dest='action', required=True))

    def cmd(self, *args):
        parsed = self.parser.parse_args(['assets', *map(str, args)])
        return assets.command(self.root, parsed)

    def add(self, key, *args):
        return self.cmd('add', key, '--source', '自制', '--license', 'own',
                        '--name', '铝壳', '--usage', '测试', *args)

    def test_register_search_and_no_replace(self):
        record = self.add('case@1', '--model', self.model, '--unit', 'mm', '--detail', 'close')
        self.assertEqual(record['kind'], 'model')
        self.assertEqual(record['version'], 1)
        self.assertEqual(record['unit'], 'mm')
        self.assertEqual(record['files']['model']['sha256'], digest(self.model))
        self.assertEqual(record, self.cmd('show', 'case@1'))
        with self.assertRaises(FileExistsError):
            self.add('case@1', '--model', self.model)
        self.add('case@2', '--model', self.model)
        self.assertEqual(len(self.cmd('list', '--query', '铝', '--kind', 'model')['assets']), 2)
        self.assertEqual(self.cmd('list', '--kind', 'pbr')['assets'], [])
        self.assertEqual(self.cmd('check')['verified'], ['case@1', 'case@2'])
        self.assertNotEqual(record['sha256'], self.cmd('show', 'case@2')['sha256'])

    def test_pbr_hdri_and_collection(self):
        tex = self.add('paint@1', '--base-color', self.tex, '--normal', self.tex,
                       '--roughness', self.tex, '--metallic', self.tex)
        for role, info in tex['files'].items():
            self.assertEqual(info['color_space'], 'sRGB' if role == 'base_color' else 'Non-Color')
        hdri = self.root/'sky.hdr'
        hdri.write_bytes(b'#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n')
        self.assertEqual(self.add('sky@1', '--hdri', hdri)['files']['hdri']['color_space'],
                         'Linear Rec.709')
        blend = self.root/'case.blend'
        blend.write_bytes(b'BLENDER-v500dummy')
        with self.assertRaises(ValueError):
            self.add('pack@1', '--model', blend)
        self.assertEqual(self.add('pack@1', '--model', blend, '--collection', 'Shell')['collection'],
                         'Shell')
        with self.assertRaises(ValueError):
            self.add('error@1', '--model', self.model, '--collection', 'Extra')
        with self.assertRaises(ValueError):
            self.add('error@1', '--hdri', hdri, '--normal', self.tex)

    def test_glb_external_refs_and_invalid_headers(self):
        for data in [glb(images=[{'uri': '../side.png'}]),
                     glb(extensions={'test': {'uri': 'https://example.invalid/a.bin'}}),
                     glb()[:-1], b'not a model']:
            self.model.write_bytes(data)
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                self.add('case@1', '--model', self.model)
            self.assertFalse((self.root/'assets'/'case@1').exists())
        self.model.write_bytes(glb(images=[{'uri': 'data:image/png;base64,ZGF0YQ=='}]))
        self.add('case@1', '--model', self.model)

    def test_only_used_assets_and_snapshot_isolation(self):
        self.assertEqual(assets.snapshot(self.root, self.run, []), {})
        self.assertFalse((self.run/'assets').exists())
        self.add('paint@1', '--base-color', self.tex)
        self.add('case@1', '--model', self.model)
        with self.assertRaises(ValueError):
            assets.verify(self.root, {'case@1': 'hdri'})
        records = assets.snapshot(self.root, self.run, ['case@1', 'case@1'])
        self.assertEqual(list(records), ['case@1'])
        self.assertEqual([x.name for x in (self.run/'assets').iterdir()], ['case@1'])
        self.model.unlink()
        (self.root/'assets'/'case@1'/'model.glb').write_bytes(b'broken')
        self.assertEqual(assets.verify(self.run, {'case@1': 'model'}), records)
        with self.assertRaises(ValueError):
            assets.verify(self.root, ['case@1'])
        with self.assertRaises(ValueError):
            assets.snapshot(self.root, self.root, ['paint@1'])
        record = self.run/'assets'/'case@1'/'asset.json'
        data = read_json(record)
        data['usage'] = 'new scope'
        write_json(record, data)
        with self.assertRaises(ValueError):
            assets.verify(self.run, ['case@1'])

    def test_identifiers_source_symlinks_and_metadata(self):
        for value in [None, '../a@1', 'x@01', 'x', 'x@0', 'con@2', 'a@1/../../b', 'x@+1']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                assets.reference(value)
        fake = self.root/'soft.glb'
        fake.symlink_to(self.model)
        with self.assertRaises(ValueError):
            self.add('test@1', '--model', fake)
        link = self.root/'alias'
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.add('test@1', '--model', link/self.model.name)
        with self.assertRaises(ValueError):
            self.add('test@1', '--model', self.model, '--usage', ' ')
        self.add('test@1', '--model', self.model)
        item = self.root/'assets'/'test@1'/'model.glb'
        item.unlink()
        item.symlink_to(self.model)
        with self.assertRaises(ValueError):
            self.cmd('check', 'test@1')

    def test_reject_rogue_member_and_partial_snapshot(self):
        self.add('test@1', '--model', self.model)
        with self.assertRaises((ValueError, FileNotFoundError)):
            assets.snapshot(self.root, self.run, ['test@1', 'unknown@2'])
        self.assertFalse((self.run/'assets').exists())
        path = self.root/'assets'/'test@1'/'asset.json'
        data = read_json(path)
        data['files']['model']['file'] = '../../sample.glb'
        write_json(path, data)
        with self.assertRaises(ValueError):
            self.cmd('show', 'test@1')

    def test_ignore_non_catalog_files_and_check_requested_revision_only(self):
        self.add('old@1', '--model', self.model)
        self.add('new@1', '--model', self.model)
        library = self.root/'assets'
        (library/'README.md').write_text('local notes')
        (library/'old@1'/'model.glb').write_bytes(b'corrupt')
        self.assertEqual(self.cmd('check', 'new@1')['verified'], ['new@1'])
        self.assertEqual(len(self.cmd('list')['assets']), 2)
        with self.assertRaises(ValueError):
            self.cmd('check')

    def test_bad_media_and_reserved_filenames(self):
        self.tex.write_bytes(b'Oops')
        with self.assertRaises(ValueError):
            self.add('brick@1', '--base-color', self.tex)
        with self.assertRaises(ValueError):
            self.add('bad@1', '--model', self.root/'payload.py')
        with self.assertRaises(ValueError):
            self.add('con@1', '--model', self.model)
        self.assertFalse(self.cmd('list')['assets'])

    def test_library_symlink_is_never_followed(self):
        (self.root/'assets').symlink_to(self.run, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.add('case@1', '--model', self.model)
        self.assertEqual(list(self.run.iterdir()), [])
