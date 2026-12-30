"""Exercise the real GLB importer and re-open, with no inference or HTTP."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from bvl import cli
from test_meshgen import tetra


class ImportTest(TestCase):
    def test_import_and_reopen(self):
        with TemporaryDirectory() as tmp, patch.object(cli,'ROOT',Path(tmp)):
            glb=Path(tmp)/'tetra.glb'
            glb.write_bytes(tetra())
            self.assertEqual(cli.main(['meshgen','sample','--import-glb',str(glb)])['state'],'imported')
            glb.unlink()
            result=cli.main(['meshgen','sample','--build'])
            self.assertEqual(result['state'],'built')
            self.assertEqual(result['inspection']['vertices'],4)
            self.assertEqual(result['inspection']['polygons'],4)
            self.assertEqual(cli.main(['meshgen','sample']),result)
