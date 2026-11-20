"""Check map registration against the installed WARNO source layouts."""

import os
from pathlib import Path
import unittest

from warno_ag.archives import read_directory
from warno_ag.cndf import decode
from warno_ag.public_world import _installed_map_revision, _reusable_registration
from warno_ag.strategic_map_package import map_definition_layout


class StrategicMapDefinitionLayoutTest(unittest.TestCase):
    def setUp(self):
        game = os.environ.get('WARNO_GAME_ROOT')
        if not game:
            self.skipTest('WARNO_GAME_ROOT is not set')
        self.game = Path(game)
        if not (self.game / 'Data/PC/210942/Maps/_2x2_CampagneStrat_2_Definition.dat').is_file():
            self.skipTest('Installed 210942 map Definition is unavailable')

    def _source(self, revision):
        path = self.game / f'Data/PC/{revision}/Maps/_2x2_CampagneStrat_2_Definition.dat'
        self.assertTrue(path.is_file())
        return path, [entry.path for entry in read_directory(path.read_bytes())[1]]

    def _resources(self, revision):
        path, _ = self._source(revision)
        raw = path.read_bytes()
        header, entries, _ = read_directory(raw)
        return {entry.path: raw[header.file_offset + entry.offset:
                                header.file_offset + entry.offset + entry.size]
                for entry in entries}

    def test_installed_map_layouts_and_stale_cache(self):
        old_path, old_resources = self._source('201602')
        _, current_resources = self._source('210942')
        name = '_2x2_CampagneStrat_2'
        self.assertEqual(map_definition_layout(old_resources, name), '201602')
        self.assertEqual(map_definition_layout(current_resources, name), '210942')
        self.assertEqual(_installed_map_revision(self.game), '210942')
        self.assertFalse(_reusable_registration(old_path, name, '210942'))
        self.assertTrue(_reusable_registration(old_path, name, '201602'))

    def test_current_definition_requires_all_transaction_companions(self):
        _, resources = self._source('210942')
        self.assertEqual(len(resources), 9)
        with self.assertRaisesRegex(ValueError, 'Unsupported strategic map Definition layout'):
            map_definition_layout(resources[:-1], '_2x2_CampagneStrat_2')

    def test_current_map_identity_and_datapack_mounts(self):
        name = '_2x2_CampagneStrat_2'
        for revision in ('210942', '212400'):
            if not (self.game / f'Data/PC/{revision}/Maps/{name}_Definition.dat').is_file():
                continue
            with self.subTest(revision=revision):
                resources = self._resources(revision)
                self.assertEqual(map_definition_layout(resources, name), '210942')
                _, info = decode(resources[f'NDF/Maps/{name}/MapDefinition.txn'])
                roots = [obj for obj in info['objects'] if obj['is_top_object']]
                self.assertEqual([obj['class'] for obj in roots], ['TMapDefinition'])
                properties = {prop['property_name']: prop['value'].get('value')
                              for prop in roots[0]['properties']}
                self.assertEqual(properties['Name'], name)
                self.assertEqual(properties['Size'], [1310720.0, 1310720.0])
                _, loader = decode(resources[f'NDF/Maps/{name}/MapLoader.txn'])
                for suffix in ('', '_Shooting', '_Stickers'):
                    self.assertIn(f'UserDatapacks:/Maps/{name}{suffix}.dat', loader['strings'])
                self.assertIn(f'Maps/{name}_Details.dat', loader['strings'])


if __name__ == '__main__':
    unittest.main()
