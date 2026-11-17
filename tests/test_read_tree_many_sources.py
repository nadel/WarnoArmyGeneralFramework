"""Keep large mod inventories safe without restatting every ancestor per file."""

from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from warno_ag.deployment import read_tree


class ReadTreeManySourcesTest(unittest.TestCase):
    def test_inventory_checks_each_file_once(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'mod'
            folder = root / 'GameData/Generated'
            folder.mkdir(parents=True)
            expected = {}
            for index in range(100):
                name = f'GameData/Generated/source_{index}.ndf'
                data = str(index).encode()
                (root / name).write_bytes(data)
                expected[name] = data
            original = Path.lstat
            calls = []

            def observed(path, *args, **kwargs):
                calls.append(Path(path))
                return original(path, *args, **kwargs)

            with patch.object(Path, 'lstat', observed):
                self.assertEqual(read_tree(root), expected)
            self.assertLessEqual(calls.count(root), 3)
            self.assertTrue(all(calls.count(root / name) == 1 for name in expected))

    def test_rejects_file_and_directory_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'mod'
            root.mkdir()
            outside = Path(temporary) / 'outside.ndf'
            outside.write_bytes(b'outside')
            (root / 'source.ndf').symlink_to(outside)
            with self.assertRaisesRegex(ValueError, 'Non-regular file'):
                read_tree(root)
            (root / 'source.ndf').unlink()
            (root / 'Source').symlink_to(Path(temporary), target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'Redirected filesystem path'):
                read_tree(root)

    def test_rejects_windows_reparse_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'mod'
            folder = root / 'GameData'
            folder.mkdir(parents=True)
            original = Path.lstat

            def reparse(path, *args, **kwargs):
                result = original(path, *args, **kwargs)
                if Path(path) == folder:
                    return SimpleNamespace(st_mode=result.st_mode,
                                           st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
                return result

            with patch.object(Path, 'lstat', reparse):
                with self.assertRaisesRegex(ValueError, 'Redirected filesystem path'):
                    read_tree(root)


if __name__ == '__main__':
    unittest.main()
