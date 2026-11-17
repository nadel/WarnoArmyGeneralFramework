import hashlib
import os
from pathlib import Path
import tempfile
import unittest

from scripts.repair_levelbuild_graphic_settings import OLD_WINDOWS_SHA256, repair
from warno_ag.game_resources import ResourceSet
from warno_ag.strategic_map_source import (
    BRICO_GRASS_CURRENT, BRICO_GRASS_OLD, write_blank_levelbuild_source,
)


class LevelBuildGraphicSettingsTests(unittest.TestCase):
    def test_generated_brico_grass_matches_installed_stock_map(self):
        game = os.environ.get('WARNO_GAME_ROOT')
        if not game:
            self.skipTest('WARNO_GAME_ROOT is not set')
        archive = (Path(game) / 'Data/PC/201602/210942/Maps'
                   / '_2x2_CampagneStrat_2_Details.dat')
        if not archive.is_file():
            self.skipTest('Installed strategic map Details are unavailable')
        stock = ResourceSet.archive(archive).read('GraphicSettings.ndf').decode('utf-8-sig')
        self.assertIn('BricoGrass = ' + BRICO_GRASS_CURRENT, stock)

    def test_new_source_uses_installed_stock_reference_and_repairs_old_windows_file(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'LevelBuild'
            first = root / 'AGF_first'
            write_blank_levelbuild_source(first, map_name='AGF_first', texture_size=2)
            path = first / 'GraphicSettings.ndf'
            current = path.read_bytes()
            self.assertIn(BRICO_GRASS_CURRENT.encode(), current)
            self.assertNotIn(BRICO_GRASS_OLD.encode(), current)
            old = current.replace(BRICO_GRASS_CURRENT.encode(), BRICO_GRASS_OLD.encode())
            old = old.replace(b'\n', b'\r\n')
            self.assertEqual(hashlib.sha256(old).hexdigest(), OLD_WINDOWS_SHA256)
            path.write_bytes(old)
            backup = Path(folder) / 'backup'
            result = repair(root, backup)
            self.assertEqual(result['maps'], ['AGF_first'])
            self.assertEqual((backup / 'AGF_first/GraphicSettings.ndf').read_bytes(), old)
            self.assertEqual(path.read_bytes(), old.replace(BRICO_GRASS_OLD.encode(),
                                                            BRICO_GRASS_CURRENT.encode()))
            self.assertEqual(repair(root, Path(folder) / 'unused')['updated'], 0)

    def test_nonstandard_old_source_is_rejected_before_any_write(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'LevelBuild'
            good = root / 'AGF_good'
            bad = root / 'AGF_bad'
            for path in (good, bad):
                write_blank_levelbuild_source(path, map_name=path.name, texture_size=2)
                settings = path / 'GraphicSettings.ndf'
                settings.write_bytes(settings.read_bytes().replace(
                    BRICO_GRASS_CURRENT.encode(), BRICO_GRASS_OLD.encode()).replace(
                    b'\n', b'\r\n'))
            (bad / 'GraphicSettings.ndf').write_bytes(
                (bad / 'GraphicSettings.ndf').read_bytes() + b'// user edit\r\n')
            backup = Path(folder) / 'backup'
            with self.assertRaisesRegex(ValueError, 'nonstandard'):
                repair(root, backup)
            self.assertFalse(backup.exists())
            self.assertIn(BRICO_GRASS_OLD.encode(),
                          (good / 'GraphicSettings.ndf').read_bytes())


if __name__ == '__main__':
    unittest.main()
