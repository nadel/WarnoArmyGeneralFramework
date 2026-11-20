import os
from pathlib import Path
import tempfile
import unittest

from warno_ag.archives import pack_v3
from warno_ag.game_resources import GameResources, ResourceSet
from warno_ag.scenario_layout import (
    GRAPH_KINDS, ROOT_MAP, SCENARIO, ScenarioLayout, UnsupportedScenarioLayoutError,
    bruderkrieg_definition_layout, bruderkrieg_layout, bruderkrieg_source,
)


class ScenarioLayoutTests(unittest.TestCase):
    def test_logical_paths_and_class_requirements(self):
        old = ScenarioLayout('201602')
        new = ScenarioLayout('210942')
        hotfix = ScenarioLayout('212400')
        self.assertEqual(old.resource_path('ScenarioInfo'),
                         f'NDF/Scenarios/ScenarioInfo/{SCENARIO}.ndfbin')
        self.assertEqual(old.resource_path('Trophy', 'tag'),
                         f'NDF/Scenarios/Trophy/{SCENARIO}.tag')
        self.assertEqual(new.resource_path('ScenarioInfo'),
                         f'NDF/Scenarios/{SCENARIO}/ScenarioInfo.txn')
        self.assertEqual(new.resource_path('Trophy', 'txn.tag'),
                         f'NDF/Scenarios/{SCENARIO}/TrophyDef.txn.tag')
        self.assertEqual(new.resource_path('Trophy', 'dbg'),
                         f'NDF/Scenarios/{SCENARIO}/TrophyDef.dbg')
        self.assertEqual(hotfix.resource_path('ScenarioInfo'),
                         f'NDF/Scenarios/{SCENARIO}/ScenarioInfo.txn')
        self.assertEqual(old.expected_classes('ScenarioInfo'), {'TScenarioLoadInfo': 1})
        self.assertEqual(new.expected_classes('ScenarioInfo'),
                         {'TScenarioDefinition': 1, 'TClusterLoadTransaction': 2})
        self.assertEqual(new.expected_classes('ScenarioLoader'),
                         {'TClusterMountAdditionalDatapack': 1, 'TClusterLoadTransaction': 4})
        self.assertEqual(hotfix.expected_classes('ScenarioLoader'),
                         {'TClusterMountAdditionalDatapack': 1, 'TClusterLoadTransaction': 3})
        with self.assertRaisesRegex(ValueError, 'Unknown logical scenario resource'):
            old.resource_path('Unknown')
        with self.assertRaisesRegex(ValueError, 'Unknown 210942 scenario companion'):
            new.resource_path('GDScript', 'tag')
        with self.assertRaisesRegex(UnsupportedScenarioLayoutError, 'revision: 999999'):
            ScenarioLayout('999999')
        with self.assertRaisesRegex(UnsupportedScenarioLayoutError,
                                    'Unexpected 210942 ScenarioInfo graph classes'):
            new.validate_graph('ScenarioInfo',
                               {'objects': [{'class': 'TScenarioLoadInfo'}]})

    def test_unknown_selected_definition_reports_revision_and_hash(self):
        for revision in ('201602', '999999'):
            with self.subTest(revision=revision), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / 'Maps/PC').mkdir(parents=True)
                archive = root / 'Data/PC' / revision / 'Scenarios' / f'{SCENARIO}_Definition.dat'
                archive.parent.mkdir(parents=True)
                archive.write_bytes(pack_v3({'unknown.txn': b'unknown graph'}))
                game = GameResources(root)
                with self.assertRaisesRegex(UnsupportedScenarioLayoutError,
                                            rf'revision {revision}, SHA-256 [0-9a-f]{{64}}'):
                    game.scenario(SCENARIO, 'Definition')

    def test_installed_known_definitions(self):
        root = Path(os.environ.get('WARNO_GAME_ROOT', ''))
        if not os.environ.get('WARNO_GAME_ROOT') or not root.is_dir():
            self.skipTest('Set WARNO_GAME_ROOT to test installed Definition archives')
        data_root = root / 'Data/PC'
        for revision in ('201602', '210942', '211352', '212400'):
            archive = data_root / revision / 'Scenarios' / f'{SCENARIO}_Definition.dat'
            if not archive.is_file():
                self.skipTest(f'Missing installed {revision} Definition')
            with self.subTest(revision=revision):
                resources = ResourceSet.archive(archive)
                self.assertEqual(bruderkrieg_definition_layout(resources, data_root), revision)
                layout = bruderkrieg_layout(resources, data_root)
                source = bruderkrieg_source(resources, data_root)
                self.assertEqual(source['layout'], layout)
                self.assertEqual(source['source_revision'], revision)
                self.assertEqual(layout.revision, '210942' if revision == '211352' else revision)
                self.assertEqual(source['map_name'], ROOT_MAP)
                self.assertEqual(source['guid'], '5dfe3f4efe7e429588e525b2b6cf7263')
                self.assertEqual(source['archive'], archive.resolve())
                for kind in GRAPH_KINDS:
                    with self.subTest(revision=revision, kind=kind):
                        graph = layout.read_graph(resources, kind)
                        self.assertEqual(graph['source'],
                                         f'{archive.resolve()}:{layout.resource_path(kind)}')
                        self.assertGreater(graph['object_count'], 0)
                        self.assertIn(layout.resource_path(kind), resources.paths)
        with tempfile.TemporaryDirectory() as folder:
            copied_root = Path(folder)
            (copied_root / 'Maps/PC').mkdir(parents=True)
            copied = copied_root / 'Data/PC/212400/Scenarios' / f'{SCENARIO}_Definition.dat'
            copied.parent.mkdir(parents=True)
            copied.write_bytes((data_root / '212400/Scenarios' /
                                f'{SCENARIO}_Definition.dat').read_bytes())
            self.assertEqual(len(GameResources(copied_root).scenario(SCENARIO, 'Definition')), 15)
        with tempfile.TemporaryDirectory() as folder:
            relocated_root = Path(folder) / 'Data/PC'
            relocated = relocated_root / '999999/Scenarios' / f'{SCENARIO}_Definition.dat'
            relocated.parent.mkdir(parents=True)
            relocated.write_bytes((data_root / '201602/Scenarios' /
                                   f'{SCENARIO}_Definition.dat').read_bytes())
            with self.assertRaisesRegex(UnsupportedScenarioLayoutError, r'revision 999999'):
                bruderkrieg_definition_layout(ResourceSet.archive(relocated), relocated_root)

    def test_newer_unknown_definition_does_not_fall_back_to_known_revision(self):
        root = os.environ.get('WARNO_GAME_ROOT')
        if not root:
            self.skipTest('Set WARNO_GAME_ROOT to test installed Definition archives')
        installed = Path(root) / 'Data/PC'
        with tempfile.TemporaryDirectory() as folder:
            copied = Path(folder)
            (copied / 'Maps/PC').mkdir(parents=True)
            for revision in ('201602', '210942', '211352', '212400'):
                source = installed / revision / 'Scenarios' / f'{SCENARIO}_Definition.dat'
                target = copied / 'Data/PC' / revision / 'Scenarios' / source.name
                target.parent.mkdir(parents=True)
                target.write_bytes(source.read_bytes())
            game = GameResources(copied)
            selected = game.scenario(SCENARIO, 'Definition')
            self.assertEqual(bruderkrieg_definition_layout(selected, game.data_root), '212400')

            unknown = copied / 'Data/PC/999999/Scenarios' / f'{SCENARIO}_Definition.dat'
            unknown.parent.mkdir(parents=True)
            unknown.write_bytes(pack_v3({'unknown.txn': b'unknown graph'}))
            game = GameResources(copied)
            with self.assertRaisesRegex(UnsupportedScenarioLayoutError, r'revision 999999'):
                game.scenario(SCENARIO, 'Definition')


if __name__ == '__main__':
    unittest.main()
