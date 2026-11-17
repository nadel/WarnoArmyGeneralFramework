import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from warno_ag import current_campaign as campaign
from warno_ag.full_campaign import _pack_trad
from warno_ag.storage import sha256


class VanillaMapsLayoutTests(unittest.TestCase):
    def tearDown(self):
        campaign._vanilla_maps.cache_clear()

    def test_installed_210942_maps_are_pinned_and_parse(self):
        root = os.environ.get('WARNO_GAME_ROOT')
        if not root:
            self.skipTest('Set WARNO_GAME_ROOT to check the installed MAPS archive')
        archive = Path(root) / 'Data/PC' / campaign.CURRENT_MAPS_ARCHIVE
        if not archive.is_file():
            self.skipTest('The installed game has no 210942 MAPS archive')
        campaign._vanilla_maps.cache_clear()
        for language, digest in campaign.CURRENT_VANILLA_MAPS.items():
            with self.subTest(language=language):
                raw = campaign._vanilla_maps(language)
                self.assertEqual(sha256(raw), digest)
                self.assertEqual(len(campaign._trad_data(raw)), 1517)
        campaign._vanilla_maps.cache_clear()
        with patch.dict(campaign.CURRENT_VANILLA_MAPS, {'US': '0' * 64}):
            with self.assertRaisesRegex(ValueError, 'fingerprint mismatch'):
                campaign._vanilla_maps('US')

    def test_legacy_source_is_selected_when_current_archive_is_absent(self):
        payload = _pack_trad({bytes.fromhex('0100000000000000'): 'legacy map'})
        previous = {'US': ('legacy/ZZ_1.dat', sha256(payload))}
        archive = SimpleNamespace(read=lambda resource: payload)
        campaign._vanilla_maps.cache_clear()
        with patch.object(campaign, 'GAME_DATA', Path('/tmp/agf-legacy-maps-test')):
            with patch.object(campaign, 'LEGACY_VANILLA_MAPS', previous):
                with patch.object(campaign.ResourceSet, 'archive', return_value=archive) as read:
                    self.assertEqual(campaign._vanilla_maps('US'), payload)
                    read.assert_called_once_with(Path('/tmp/agf-legacy-maps-test/legacy/ZZ_1.dat'))


if __name__ == '__main__':
    unittest.main()
