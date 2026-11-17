"""Check the source files required by current ModGen transactions."""

from pathlib import Path
import shutil
import tempfile
import unittest

from warno_ag.cndf import decode
from warno_ag.native_toolchain import (
    _tag_source_relative, copy_official_mod_sources, verify_generated_tag_sources)


ROOT = Path(__file__).resolve().parents[1]
OFFICIAL = ROOT / 'artifacts/tropic-storm8/build/official-output'
WORKSPACE = ROOT / 'artifacts/compiler-workspaces/WarnoAGFEditorBuild3A024D9BCEBA'


class OfficialModSourcesTest(unittest.TestCase):
    def test_tag_source_rejects_path_escape(self):
        for source in ('GameData://tmp/secret.ndf', 'GameData:/../secret.ndf',
                       'GameData:/foo//secret.ndf', 'GameData:/C:/secret.ndf',
                       'CommonData:/foo\\secret.ndf'):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, 'Unsafe'):
                _tag_source_relative(source)

    def test_copy_matches_official_script_file_types(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / 'workspace'
            destination = Path(temporary) / 'mod'
            for relative, data in {
                'CommonData/Rules/a.ndf': b'common',
                'CommonData/Rules/ignored.webm': b'ignored',
                'GameData/Generated/a.ndf': b'generated',
                'GameData/Movies/a.webm': b'video',
                'GameData/Images/ignored.png': b'ignored',
            }.items():
                path = workspace / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            self.assertEqual(copy_official_mod_sources(workspace, destination), 3)
            self.assertEqual({path.relative_to(destination).as_posix()
                              for path in destination.rglob('*') if path.is_file()},
                             {'CommonData/Rules/a.ndf', 'GameData/Generated/a.ndf',
                              'GameData/Movies/a.webm'})

    def test_battle_order_tag_requires_its_source_files(self):
        source_tag = OFFICIAL / 'Gen/NDF/UI/BattleOrder.txn.tag'
        if not source_tag.is_file() or not WORKSPACE.is_dir():
            self.skipTest('Local official ModGen output is unavailable')
        with tempfile.TemporaryDirectory() as temporary:
            mod = Path(temporary)
            tag = mod / 'Gen/NDF/UI/BattleOrder.txn.tag'
            tag.parent.mkdir(parents=True)
            shutil.copyfile(source_tag, tag)
            with self.assertRaisesRegex(ValueError, 'Generated transaction source is missing'):
                verify_generated_tag_sources(mod)
            _, graph = decode(tag.read_bytes())
            references = graph['strings']
            for reference in references:
                relative = Path(reference.replace(':/', '/'))
                target = mod / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(WORKSPACE / relative, target)
            self.assertEqual(verify_generated_tag_sources(mod),
                             {'transaction_tags': 1, 'source_files': len(references)})


if __name__ == '__main__':
    unittest.main()
