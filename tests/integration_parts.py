"""Opt-in Blender integration. Uses an isolated temporary assembly, never a share."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from bvl import parts
from bvl.storage import digest, read_json, write_json


class LocalBlenderPartsTest(TestCase):
    def test_reopen_and_replace_one_subtree(self):
        parser = argparse.ArgumentParser()
        parts.register(parser.add_subparsers(dest='action',required=True))
        with TemporaryDirectory() as directory:
            root = Path(directory)

            def call(*args):
                return parts.command(root, parser.parse_args(['parts', *args]))

            def measured(info):
                return read_json(Path(info['scene']).parent/'measured.json')

            example = Path(__file__).resolve().parents[1]/'examples/parts/marker.json'
            original = call('build', str(example), '--name', 'first')
            solo = call('build', str(example), '--name', 'study', '--part', 'cap')
            self.assertEqual(set(measured(solo)), {'cap','snow'})
            self.assertIsNone(measured(solo)['cap']['parent'])
            revision = read_json(example)
            revision['parts'][-1]['size'] = [162,162,20]
            write_json(root/'revision.json', revision)
            edited = call('build', str(root/'revision.json'), '--name', 'second',
                          '--from-run', 'first', '--part', 'cap')
            self.assertEqual(edited['rebuilt'], ['cap','snow'])
            self.assertEqual(call('check', 'second'), edited)
            self.assertEqual(digest(Path(original['scene'])), original['files']['scene.blend'])
            before, after = measured(original), measured(edited)
            self.assertEqual(len(before),11)
            self.assertEqual({v['material'] for v in before.values()}, set(parts.PRESETS))
            self.assertAlmostEqual(before.pop('snow')['size'][0], .18, places=5)
            self.assertAlmostEqual(after.pop('snow')['size'][0], .162, places=5)
            self.assertEqual(before,after)
            Path(edited['scene']).write_bytes(b'changed')
            with self.assertRaises(ValueError):
                call('check','second')
