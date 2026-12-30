from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from examples.alpine import preview


class PreviewTests(TestCase):
    def test_rejected_source_never_opens_renderer(self):
        with TemporaryDirectory() as tmp, patch.object(preview.cli, 'main',side_effect=ValueError('gate')), patch.object(preview.subprocess,'run') as runner:
            source=Path(tmp)/'test.blend'
            source.write_bytes(b'example')
            with self.assertRaisesRegex(ValueError,'gate'):
                preview.draft('trial', source, Path(tmp)/'draft')
            self.assertFalse((Path(tmp)/'draft').exists())
            runner.assert_not_called()

    def test_existing_outputs_are_preserved(self):
        with TemporaryDirectory() as tmp:
            out=Path(tmp)
            with self.assertRaises(FileExistsError):
                preview.draft('trial',out/'not-used.blend',out)

    def test_full_sequence_required(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,'F1'):
                preview.verify_frames(Path(tmp))
