import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.clean_legacy_map_outputs import CURRENT_KINDS, LEGACY_KINDS, clean


class CleanLegacyMapOutputsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.game = self.root / 'game'
        self.generated = self.game / 'Gen/NDF/Maps'
        self.levelbuild = self.root / 'LevelBuild'
        self.backup = self.root / 'backup'

    def map(self, name, *, complete=True):
        (self.levelbuild / name).mkdir(parents=True)
        for kind in CURRENT_KINDS:
            for suffix in ('.txn', '.txn.tag', '.dbg'):
                path = self.generated / name / (kind + suffix)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(name.encode())
        if not complete:
            (self.generated / name / 'MapLoader.dbg').unlink()
        for kind in LEGACY_KINDS:
            for suffix in ('.ndfbin', '.tag'):
                path = self.generated / kind / (name + suffix)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(name.encode())

    def test_backs_up_and_removes_only_selected_legacy_files(self):
        for name in ('AGF_first', 'AGF_second', 'AGF_unselected'):
            self.map(name)
        with patch('scripts.clean_legacy_map_outputs._map_name',
                   side_effect=lambda raw, class_name: raw.decode()):
            report = clean(self.game, self.levelbuild, self.backup,
                           ('AGF_first', 'AGF_second'))
            self.assertEqual(report['files_removed'], 16)
            self.assertEqual(clean(self.game, self.levelbuild, self.root / 'unused',
                                   ('AGF_first', 'AGF_second'))['files_removed'], 0)
        manifest = json.loads((self.backup / 'cleanup.json').read_text())
        self.assertEqual(len(manifest['files']), 16)
        for name in ('AGF_first', 'AGF_second'):
            self.assertFalse((self.generated / 'MapDefinition' / (name + '.ndfbin')).exists())
            self.assertTrue((self.generated / name / 'MapDefinition.txn').is_file())
            self.assertEqual((self.backup / 'MapDefinition' / (name + '.ndfbin')).read_bytes(),
                             name.encode())
        self.assertTrue((self.generated / 'MapDefinition/AGF_unselected.ndfbin').is_file())

    def test_rejects_incomplete_current_map_before_changing_any_file(self):
        self.map('AGF_first')
        self.map('AGF_second', complete=False)
        with patch('scripts.clean_legacy_map_outputs._map_name',
                   side_effect=lambda raw, class_name: raw.decode()):
            with self.assertRaisesRegex(ValueError, 'incomplete'):
                clean(self.game, self.levelbuild, self.backup,
                      ('AGF_first', 'AGF_second'))
        self.assertFalse(self.backup.exists())
        self.assertTrue((self.generated / 'MapDefinition/AGF_first.ndfbin').is_file())


if __name__ == '__main__':
    unittest.main()
