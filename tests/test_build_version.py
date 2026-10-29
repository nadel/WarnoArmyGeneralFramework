"""Number reservation and WARNO's integer version projection."""
from pathlib import Path
import tempfile
import unittest

from warno_ag.build_version import (format_version, native_version,
                                    read_version, reserve_next_build)
from warno_ag.modconfig import scenario_config, validate_scenario_config
from warno_ag.campaign_identity import campaign_identity
from warno_ag.workshop import _workshop_config
from scripts.private_workshop_release import _version_note


SOURCE = (b'[Properties]\nName = Generated\nVersion = 0 ; generated default\n'
          b'DeckFormatVersion = 0\nModGenVersion = 201602\n'
          b'[Config]\nGFX/Pawn=0efca67d988866bcc3fbb01e73ab4168\nCosmeticOnly = 0\n')


class BuildVersionTests(unittest.TestCase):
    def test_first_two_builds_and_native_config(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            self.assertEqual(read_version(folder), {'major': 0, 'minor': 1, 'build': 0})
            self.assertEqual(reserve_next_build(folder), '0.1.001')
            self.assertEqual(reserve_next_build(folder), '0.1.002')
            version = read_version(folder)
            self.assertEqual(format_version(version), '0.1.002')
            self.assertEqual(native_version(version), 1002)
            self.assertEqual(native_version({'major': 1, 'minor': 2, 'build': 3}), 1002003)
            identity = campaign_identity({'campaign': {'id': 'coastal_defense',
                                                        'title': {'en': 'Coastal Defense'}}})
            config = scenario_config(SOURCE, 'Coastal Defense',
                                     local_mod_id=identity['local_mod_id'], build_version=version)
            parsed = validate_scenario_config(config, 'Coastal Defense',
                                              local_mod_id=identity['local_mod_id'],
                                              build_version=version)
            self.assertEqual(parsed['Properties']['Version'], '1002')
            self.assertEqual(parsed['Config']['GFX/Pawn'], '0efca67d988866bcc3fbb01e73ab4168')
            self.assertEqual(identity['display_name'], 'Coastal Defense')
            workshop = _workshop_config(config, identity, 3828459236)
            self.assertEqual(validate_scenario_config(workshop, 'Coastal Defense',
                                                       build_version=version)['Properties']['Version'], '1002')
            self.assertEqual(_version_note({'build_version': version}, 'Testing update'),
                             'Build 0.1.002: Testing update')

    def test_build_limit_and_invalid_values(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / 'version.yaml').write_text('major: 0\nminor: 1\nbuild: 999\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Build 999'):
                reserve_next_build(folder)
            self.assertFalse((folder / '.version.lock').exists())
            (folder / 'version.yaml').write_text('major: 0\nminor: 1\nbuild: nope\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'version.yaml'):
                reserve_next_build(folder)


if __name__ == '__main__':
    unittest.main()
