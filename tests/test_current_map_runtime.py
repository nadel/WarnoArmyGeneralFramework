"""Check the map produced by the installed 211352 baker, when captured locally."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from warno_ag.strategic_map_package import (
    _archive_payloads, publish_strategic_map_runtime, validate_strategic_map_runtime,
)


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'artifacts/tropic-storm8/build/package'
RECOVERED_CANDIDATE = ROOT / 'artifacts/tropic-storm8-source-recovery/candidate'


class CurrentMapRuntimeTests(unittest.TestCase):
    def setUp(self):
        if not os.environ.get('WARNO_GAME_ROOT') or not RECOVERED_CANDIDATE.is_dir():
            self.skipTest('Installed game and recovered tropic-storm8 candidate required')
        self.candidate = RECOVERED_CANDIDATE
        self.compiled = json.loads((PACKAGE / 'compiled/campaign.compiled.json').read_text())
        self.contract = self.compiled['adapter']['strategic_map']

    def test_211352_bake_and_transaction_registration_validate(self):
        report = validate_strategic_map_runtime(
            self.candidate, self.contract,
            world_assets=self.compiled.get('assets', {}).get('world'),
            strategic_grid=self.compiled['map'].get('strategic_grid'))
        self.assertEqual(report['archive_entries'][self.contract['map_name'] + '.dat'], 10)
        self.assertEqual(report['registration']['revision'], '210942')
        self.assertGreater(report['world']['instances_verified'], 0)

    def test_original_candidate_lacks_loader_datapacks(self):
        with self.assertRaisesRegex(ValueError, 'loader datapacks are missing from Maps'):
            validate_strategic_map_runtime(
                PACKAGE / 'candidate', self.contract,
                strategic_grid=self.compiled['map'].get('strategic_grid'))

    def test_publish_places_loader_datapacks_in_maps(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'Gen').mkdir()
            for relative in ('Config.ini', 'Gen/DeclaredFiles.txt'):
                shutil.copyfile(PACKAGE / 'candidate' / relative, root / relative)
            report = publish_strategic_map_runtime(
                root, self.contract,
                maps=self.candidate / 'Maps', datas_map=self.candidate / 'DatasMap',
                texture_root=self.candidate / 'Gen/PC/Texture' / self.contract['map_name'],
                world_assets=self.compiled.get('assets', {}).get('world'),
                strategic_grid=self.compiled['map'].get('strategic_grid'))
            self.assertEqual(report['registration']['revision'], '210942')
            for suffix in ('', '_Shooting', '_Stickers'):
                name = self.contract['map_name'] + suffix + '.dat'
                self.assertEqual((root / 'Maps' / name).read_bytes(),
                                 (root / 'DatasMap' / name).read_bytes())
                self.assertIn('ZZ:/Maps/' + name,
                              (root / 'Gen/DeclaredFiles.txt').read_text())

    def test_211352_main_archive_rejects_any_other_extra_resource(self):
        path = self.candidate / 'DatasMap' / (self.contract['map_name'] + '.dat')
        resources = _archive_payloads(path.read_bytes())
        self.assertEqual(len(resources), 10)
        with patch('warno_ag.strategic_map_package._archive_payloads',
                   return_value={**resources, 'Output/Unexpected.bin': b'unexpected'}):
            with self.assertRaisesRegex(ValueError, 'main archive resource mismatch'):
                validate_strategic_map_runtime(self.candidate, self.contract)


if __name__ == '__main__':
    unittest.main()
