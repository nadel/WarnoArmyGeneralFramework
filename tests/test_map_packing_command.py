import os
from pathlib import Path
import tempfile
import unittest

from warno_ag.native_world import baked_map_pack_command, map_registration_pack_command
from warno_ag.public_world import _payload
from warno_ag.strategic_map_package import RUNTIME_TEXTURES


class MapPackingCommandTests(unittest.TestCase):
    def test_commands_match_installed_batch_file_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            game, local = root / 'game', root / 'local'
            self.assertEqual([str(item) for item in baked_map_pack_command(game, local)], [
                str(game / 'Tools/DataPacker.exe'), 'pack',
                'DataPacking/datapack_baked_map.ndf', '../Gen/DatasMap/MapName.ndf',
                '-gendir', '../Gen', '-local-data', 'EugenSystems/WARNO',
                '-outputdir', str(local / 'Datapacks/Maps'),
            ])
            self.assertEqual([str(item) for item in map_registration_pack_command(game)], [
                str(game / 'Tools/DataPacker.exe'), 'pack',
                'DataPacking/datapack_local_maps.ndf', '-gendir', '../Gen',
                '-local-data', 'EugenSystems/WARNO',
            ])

    def test_public_payload_uses_new_baked_archives_in_official_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            game, local = root / 'game', root / 'local'
            name = 'AGF_test'
            official = local / 'Datapacks/Maps'
            stale = local / 'DatasMap'
            official.mkdir(parents=True)
            stale.mkdir()
            for suffix in ('_Definition', '_Details', '_Assets', '', '_Shooting', '_Stickers'):
                (official / (name + suffix + '.dat')).write_bytes(b'official-' + suffix.encode())
            for suffix in ('', '_Shooting', '_Stickers'):
                (stale / (name + suffix + '.dat')).write_bytes(b'stale')
            textures = game / 'Gen/PC/Texture' / name
            textures.mkdir(parents=True)
            for filename in RUNTIME_TEXTURES:
                (textures / filename).write_bytes(b'texture')
            payload = _payload(local, game, name, root / 'output')
            for suffix in ('', '_Shooting', '_Stickers'):
                self.assertEqual((payload / 'DatasMap' / (name + suffix + '.dat')).read_bytes(),
                                 b'official-' + suffix.encode())

    def test_installed_game_has_the_batch_file_inputs(self):
        game = os.environ.get('WARNO_GAME_ROOT')
        if not game:
            self.skipTest('WARNO_GAME_ROOT is not set')
        root = Path(game)
        self.assertTrue((root / 'Tools/DataPacking/datapack_baked_map.ndf').is_file())
        self.assertTrue((root / 'Tools/DataPacking/datapack_local_maps.ndf').is_file())
        self.assertTrue((root / 'Gen/DatasMap/MapName.ndf').is_file())
        batch = (root / 'Tools/LaunchMapBaking.bat').read_text(encoding='utf-8')
        self.assertIn('DataPacker.exe pack DataPacking/datapack_baked_map.ndf '
                      '../Gen/DatasMap/MapName.ndf', batch)


if __name__ == '__main__':
    unittest.main()
