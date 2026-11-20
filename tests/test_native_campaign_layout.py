import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from warno_ag.game_resources import ResourceSet
from warno_ag.native_campaign_source import NativeCampaignReader
from warno_ag.scenario_layout import ROOT_MAP, SCENARIO


class NativeCampaignLayoutTests(unittest.TestCase):
    def test_catalog_reads_both_installed_bruderkrieg_layouts(self):
        root = Path(os.environ.get('WARNO_GAME_ROOT', ''))
        if not os.environ.get('WARNO_GAME_ROOT') or not root.is_dir():
            self.skipTest('Set WARNO_GAME_ROOT to test installed Definition archives')
        for revision, suffix in (('201602', 'ndfbin'), ('210942', 'txn'),
                                 ('211352', 'txn'), ('212400', 'txn')):
            archive = root / 'Data/PC' / revision / 'Scenarios' / f'{SCENARIO}_Definition.dat'
            if not archive.is_file():
                self.skipTest(f'Missing installed {revision} Definition')
            with self.subTest(revision=revision):
                resources = ResourceSet.archive(archive)
                game = SimpleNamespace(root=root, data_root=root / 'Data/PC',
                                       campaigns=lambda: (SCENARIO,),
                                       scenario=lambda scenario, kind: resources)
                reader = NativeCampaignReader.__new__(NativeCampaignReader)
                reader.game = game
                reader.text = lambda scenario, token, fallback, **kwargs: {'en': fallback, 'ru': fallback}
                catalog = reader.catalog()['campaigns']
                self.assertEqual(len(catalog), 1)
                self.assertEqual(catalog[0]['map_name'], ROOT_MAP)
                self.assertEqual(catalog[0]['definition_revision'], revision)
                self.assertEqual(catalog[0]['definition_archive'], str(archive.resolve()))
                _, _, script_path, source_revision, _ = reader._scenario_source(SCENARIO)
                self.assertEqual(source_revision, revision)
                self.assertTrue(script_path.endswith('.' + suffix))


if __name__ == '__main__':
    unittest.main()
