"""Check the guides, local examples and public-facing media on source or ZIP."""
from pathlib import Path
import re
import struct
from unittest import TestCase

from bvl import project

ROOT = Path(__file__).resolve().parents[1]


class Distribution(TestCase):
    def test_guides_link_to_checkout(self):
        guides = [*ROOT.glob('*.md'), *ROOT.glob('docs/*.md'),
                  *(ROOT/'examples').rglob('*.md'), *(ROOT/'.agents/skills').rglob('*.md'),
                  ROOT/'Start.html', ROOT/'docs/materials.html']
        for guide in guides:
            body = guide.read_text(encoding='utf-8')
            links = re.findall(r'\]\(([^)\s]+)\)',body)
            links.extend(re.findall(r'<(?:img|a)\b[^>]*?\b(?:src|href)="([^"]+)"',body))
            for link in links:
                if link.startswith('https://'):
                    continue
                with self.subTest(guide=guide.name, link=link):
                    name, _, anchor = link.partition('#')
                    path = (guide.parent/name).resolve() if name else guide
                    self.assertTrue(path.is_relative_to(ROOT) and path.is_file(), path)
                    if anchor:
                        headings = re.findall(r'^#+ +(.+?)\s*$',path.read_text(encoding='utf-8'),re.M)
                        self.assertIn(anchor, [heading.lower().replace(' ','-') for heading in headings])

    def test_templates_are_self_contained(self):
        for name in ('debut','showcase','plate','cover','clockwork','wheel','fullhd','atelier'):
            with self.subTest(example=name):
                p = project.source(ROOT/'examples'/name/'project.json')
                self.assertFalse(project.asset_refs(p))
                result = project.preflight(p, ROOT)
                if name in ('debut','showcase'):
                    self.assertEqual(result['seconds'], 2)
                    self.assertEqual(result['timeline'][1]['first'], 11 if name=='debut' else 21)

    def test_docs_renders_have_no_blender_text_chunks(self):
        for name in ('orrery','model','surface','light'):
            picture = ROOT/'docs/media'/(name+'.png')
            with picture.open('rb') as f:
                self.assertEqual(f.read(8), b'\x89PNG\r\n\x1a\n')
                while True:
                    size, tag = struct.unpack('>I4s', f.read(8))
                    self.assertNotIn(tag, (b'tEXt',b'iTXt',b'zTXt'))
                    f.seek(size+4, 1)
                    if tag == b'IEND':
                        break
                self.assertFalse(f.read(1))

    def test_release_includes_project_and_third_party_licenses(self):
        from scripts import package
        from bvl import skills
        self.assertTrue({'LICENSE', 'NOTICE.md'} <= package.TOP)
        self.assertIn('Version 3, 29 June 2007', (ROOT/'LICENSE').read_text(encoding='utf-8'))
        for guide in ('README.md', 'README.en.md', 'NOTICE.md', 'Start.html'):
            self.assertIn('GPL-3.0-or-later', (ROOT/guide).read_text(encoding='utf-8'))
        for entry in skills.catalog(ROOT)['skills']:
            self.assertTrue(package.allowed(entry['license_file']))

    def test_archive_excludes_unreviewed_material(self):
        from scripts import package
        for good in ('AGENTS.md','docs/media/model.png','tests/test_setup.py','examples/cover/project.json'):
            self.assertTrue(package.allowed(good))
        for bad in ('runs/job.json','.local/hardware.json','assets/licence.txt','docs/dump.zip',
                    'docs/.env','docs/media/personal.png','bvl/../runs/notices.py','secrets.yaml'):
            self.assertFalse(package.allowed(bad))

    def test_only_prepared_guide_receives_the_movie(self):
        from scripts import package
        import base64
        movie = b'test input'
        template = (ROOT/'Start.html').read_bytes()
        if b'data-film=""' not in template:  # The release ZIP already embeds the approved MP4.
            self.assertIn(b'data-film="data:video/mp4;base64,', template)
            return
        self.assertIn(base64.b64encode(movie), package.embed(template, movie))
        with self.assertRaises(ValueError):
            package.embed(b'<html></html>', movie)
