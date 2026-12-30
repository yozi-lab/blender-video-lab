"""Exercise discovery, portable package boundaries and input validation without Blender."""
import ast
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from bvl import cli, flight
from bvl.storage import read_json
from scripts import package

ROOT = Path(__file__).resolve().parents[1]


class SkillKit(TestCase):
    def test_catalog_and_archive_include_only_the_two_reviewed_skills(self):
        from bvl import skills
        found = cli.main(['skills'])
        self.assertEqual({entry['name'] for entry in found['skills']},
                         {'nano-code2video','blender-pbr-materials'})
        for item in found['skills']:
            for key in ('entry','guide','license_file'):
                self.assertTrue((ROOT/item[key]).is_file())
            self.assertIn(item['license'], ('MIT','Apache-2.0'))
            self.assertTrue(item['origin'].startswith('https://github.com/'))
            self.assertRegex(item['revision'],r'^[a-f0-9]{40}$')
        for name in skills.FILES:
            self.assertTrue(package.allowed(name),name)
            self.assertTrue((ROOT/name).is_file(),name)
        for name in ('.agents/skills/private/SKILL.md','.agents/settings.json',
                     '.agents/skills/nano-code2video/.env',
                     '.agents/skills/blender-pbr-materials/scripts/unknown.py',
                     '.agents/skills/blender-pbr-materials/scripts/../LICENSE'):
            self.assertFalse(package.allowed(name),name)

    def test_material_gallery_is_complete_and_offline(self):
        from bvl import material
        import re
        html = (ROOT/'docs/materials.html').read_text(encoding='utf-8')
        catalog = html.split('const data=[')[1].split('];')[0]
        keys = re.findall(r"\['([a-z]+)',",catalog)
        self.assertCountEqual(keys,material.PRESETS)
        for key in keys:
            for light in ('neutral','grazing'):
                name = f'docs/media/materials/{key}-{light}.jpg'
                self.assertTrue(package.allowed(name),name)
                data = (ROOT/name).read_bytes()
                self.assertTrue(data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'))
                self.assertNotIn(b'Exif\0\0',data)
                self.assertNotIn(b'/private/',data)
        self.assertNotIn('https://',html)

    def test_incomplete_bundle_fails_without_downloads(self):
        from bvl import skills
        with tempfile.TemporaryDirectory() as d, patch('subprocess.run',side_effect=AssertionError):
            with self.assertRaises((ValueError,FileNotFoundError)):
                skills.catalog(Path(d))

    def test_flight_trace_no_assets_no_blender(self):
        plan = ROOT/'examples/flight/north.json'
        with tempfile.TemporaryDirectory() as d, patch.object(cli,'ROOT',Path(d)), \
                patch('bvl.tools.blender',side_effect=AssertionError), \
                patch('bvl.tools.configure_path',side_effect=AssertionError):
            info = cli.main(['flight','trial','--trace',str(plan)],configure=True)
            self.assertEqual(info['state'],'trajectory_only')
            self.assertEqual(info['frames_per_take'],84)
            self.assertEqual(info['seconds_per_take'],3.5)
            computed = flight.track(read_json(plan))
            for field, fn in (('positive', max), ('negative', min)):
                row = info[field]
                self.assertEqual(row['bank_deg'],fn(f['bank'] for f in computed))
                self.assertEqual(row['bank_deg'],computed[row['frame']-1]['bank'])
                self.assertEqual(row['level_frame'],row['frame'])
                self.assertEqual(row['banked_frame'],row['frame']+len(computed))
                self.assertIn(row['level_frame'],info['events'])
                self.assertIn(row['banked_frame'],info['events'])
            self.assertIn(1, info['events'])
            self.assertIn(168, info['events'])
            self.assertFalse(list(Path(d).iterdir()))

    def test_material_presets_match_pinned_builder(self):
        from bvl import material
        source = ROOT/'.agents/skills/blender-pbr-materials/scripts/build_pbr_material.py'
        module = ast.parse(source.read_text(encoding='utf-8'))
        node = next(n for n in module.body if isinstance(n,ast.Assign)
                    and getattr(n.targets[0],'id',None)=='PRESETS')
        self.assertEqual(set(ast.literal_eval(node.value)), set(material.PRESETS))
        self.assertEqual(len(material.PRESETS),18)

    def test_invalid_options_and_missing_asset_never_launch_blender(self):
        with tempfile.TemporaryDirectory() as d, patch.object(cli,'ROOT',Path(d)), \
                patch('bvl.tools.blender',side_effect=AssertionError):
            for args in (['../x','--preset','gold'],['demo','--preset','glass','--wear','-1'],
                         ['demo','--preset','paint','--dust','nan'],
                         ['demo','--preset','paint','--color','0','0','2'],
                         ['demo','--preset','copper','--dx-normal'],
                         ['demo','--asset','missing@1'],['demo','--check','--wear','0.5']):
                with self.subTest(args=args), self.assertRaises((ValueError,FileNotFoundError)):
                    cli.main(['material']+args)
            self.assertFalse((Path(d)/'runs/materials/demo').exists())

    def test_existing_material_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d, patch.object(cli,'ROOT',Path(d)), \
                patch('bvl.tools.blender',side_effect=AssertionError):
            folder = Path(d)/'runs/materials/old'
            folder.mkdir(parents=True)
            file = folder/'material.blend'
            file.write_bytes(b'previous')
            with self.assertRaises(FileExistsError):
                cli.main(['material','old','--preset','gold'])
            self.assertEqual(file.read_bytes(),b'previous')
