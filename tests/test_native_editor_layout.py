"""Installed-source checks for native clone and frozen script layouts."""
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from warno_ag.game_resources import ResourceSet
from warno_ag.cndf import decode
from warno_ag.native_ai_creation import ai_creation_adapter
from warno_ag.native_campaign_clone import clone_native_definition
from warno_ag.native_campaign_source import capture_native_campaign
from warno_ag.native_editor_build import build_native_editor_artifacts
from warno_ag.native_frozen import add_native_frozen, verify_native_frozen
from warno_ag.native_source_layout import captured_script_path, tag_guid, target_script_path
from warno_ag.native_turn_events import maximum_turn, turn_event_adapter
from warno_ag.scenario_layout import bruderkrieg_layout
from warno_ag.storage import sha256


SCENARIO = 'CampagneStrat_Bruderkrieg'
TARGET = 'CampagneStrat_AGFNativeLayoutTest'


class NativeEditorLayoutTests(unittest.TestCase):
    def test_native_artifact_build_selects_each_captured_definition(self):
        game_root = Path(os.environ.get('WARNO_GAME_ROOT',
            '/mnt/d/SteamLibrary/steamapps/common/WARNO'))
        data_root = game_root / 'Data/PC'
        detail_archives = list(data_root.glob('*/Scenarios/' + SCENARIO + '_Details.dat'))
        if not detail_archives:
            self.skipTest('Installed WARNO Details are unavailable')
        details = ResourceSet.layers(detail_archives, data_root)
        image = io.BytesIO()
        Image.new('RGB', (2, 2)).save(image, format='WEBP')
        game = SimpleNamespace(root=game_root, map=lambda name, kind: SimpleNamespace(
            read=lambda path: image.getvalue()))
        with tempfile.TemporaryDirectory() as temporary:
            for revision in ('201602', '210942', '211352', '212400'):
                with self.subTest(revision=revision):
                    archive = data_root / revision / 'Scenarios' / (SCENARIO + '_Definition.dat')
                    definition = ResourceSet.archive(archive)
                    script_path = bruderkrieg_layout(definition, data_root).resource_path('GDScript')
                    script_raw = definition.read(script_path)
                    projection = {'scenario': SCENARIO, 'map': {'name': '_2x2_CampagneStrat_2'},
                                  'script': {'path': script_path, 'sha256': sha256(script_raw)}}
                    reader = SimpleNamespace(game=game, read=lambda scenario: projection,
                        resource_sets=lambda scenario, map_name: {
                            'scenario_definition': definition, 'scenario_details': details})
                    snapshot = Path(temporary) / (revision + '-source')
                    manifest = capture_native_campaign(reader, SCENARIO, snapshot)
                    title = {'en': 'Native layout test', 'ru': 'Native layout test'}
                    state = {'title': title, 'world': {'markers': []}, 'playable_polygons': []}
                    compiled = {'snapshot': str(snapshot), 'original_scenario': SCENARIO,
                                'source_script_path': script_path,
                                'source_manifest_sha256': sha256((snapshot / 'native-source.json').read_bytes()),
                                'identity': {'scenario': TARGET}, 'world_changes': [],
                                'heightmap_changed': False, 'surface_changed': False,
                                'battalion_edits': [], 'entity_bindings': [], 'rule_edits': [],
                                'placement_edits': [], 'camp_by_side': None,
                                'state': state, 'baseline': state, 'changes': [],
                                'frozen_deployments': [], 'action_point_deployments': [],
                                'initial_readiness_deployments': []}
                    destination = Path(temporary) / (revision + '-artifacts')
                    with patch('warno_ag.native_editor_build.compile_native_source', return_value=compiled):
                        report = build_native_editor_artifacts(None, None, destination)
                    self.assertEqual(report['definition_clone']['verification']['resources_verified'],
                                     len(definition.paths))
                    self.assertEqual(report['source_definition'][script_path], sha256(script_raw))
                    self.assertTrue((destination / 'Scenarios' / (TARGET + '_Definition.dat')).is_file())

    def test_snapshot_script_path_requires_matching_projection_and_resource(self):
        with tempfile.TemporaryDirectory() as temporary:
            snapshot = Path(temporary)
            path = f'NDF/Scenarios/{SCENARIO}/GDScript.txn'
            projection = json.dumps({'scenario': SCENARIO,
                'script': {'path': path, 'sha256': 'source-hash'}}).encode()
            (snapshot / 'campaign.json').write_bytes(projection)
            manifest = {'projection_file': 'campaign.json',
                        'projection_sha256': sha256(projection),
                        'resources': [{'scope': 'scenario_definition', 'path': path,
                                       'sha256': 'source-hash'}]}
            self.assertEqual(captured_script_path(manifest, snapshot, SCENARIO), path)
            manifest['resources'][0]['sha256'] = 'other-hash'
            with self.assertRaisesRegex(ValueError, 'differs from its projection'):
                captured_script_path(manifest, snapshot, SCENARIO)

    def test_definition_clone_and_frozen_deployment_on_both_sources(self):
        game_root = Path(os.environ.get('WARNO_GAME_ROOT',
            '/mnt/d/SteamLibrary/steamapps/common/WARNO'))
        data_root = game_root / 'Data/PC'
        if not data_root.exists():
            self.skipTest('Installed WARNO source is unavailable')
        with tempfile.TemporaryDirectory() as temporary:
            snapshot = Path(temporary)
            (snapshot / 'native-source.json').write_text(
                json.dumps({'game_root': str(game_root)}), encoding='utf-8')
            for revision in ('201602', '210942', '211352', '212400'):
                with self.subTest(revision=revision):
                    archive = data_root / revision / 'Scenarios' / (SCENARIO + '_Definition.dat')
                    source = ResourceSet.archive(archive)
                    layout = bruderkrieg_layout(source, data_root)
                    self.assertEqual(layout.revision,
                                     '210942' if revision == '211352' else revision)
                    original = {path: source.read(path) for path in source.paths}
                    _, proof = clone_native_definition(original, SCENARIO, TARGET)
                    self.assertEqual(proof['verification']['guid_fields_verified'], 2)
                    self.assertEqual(proof['verification']['resources_verified'], len(original))
                    script_path = layout.resource_path('GDScript')
                    _, source_graph = decode(original[script_path])
                    digest = sha256(original[script_path])
                    ai = ai_creation_adapter(SCENARIO, digest)
                    turn = turn_event_adapter(SCENARIO, digest)
                    self.assertIsNotNone(ai)
                    self.assertIsNotNone(turn)
                    parent = source_graph['objects'][ai['parent']]
                    actions = [item['object_id'] for prop in parent['properties']
                               if prop['property_name'] == 'SubActions'
                               for item in prop['value']['items']]
                    self.assertEqual(parent['class'], 'TGDDescriptorSimultaneous')
                    self.assertEqual(actions, ai['source_actions'])
                    self.assertEqual(source_graph['objects'][ai['defend']]['class'],
                                     'TGDDescriptorStrategicDefend')
                    if revision in ('210942', '211352', '212400'):
                        max_turn = source_graph['objects'][turn['max_turn_object']]
                        self.assertEqual(max_turn['class'], 'TGDVariableInteger')
                        self.assertEqual(next(prop['value']['value'] for prop in max_turn['properties']
                                              if prop['property_name'] == 'Value'), 12)
                        self.assertNotIn(max_turn['id'], source_graph['exports'])
                        self.assertEqual(maximum_turn(turn, source_graph, [], []), 12)
                    else:
                        self.assertEqual(maximum_turn(turn, source_graph,
                            [{'id': 'max', 'name': 'TourMax'}],
                            [{'id': 'max', 'value': 12}]), 12)
                    for side in turn['sides'].values():
                        self.assertEqual(side['source_actions'], actions)
                        self.assertEqual([source_graph['objects'][index]['class']
                                          for index in side['subtree']], [
                            'TGDDescriptorSequential', 'TGDDescriptorWaitCondition',
                            'TGDConditionAnd', 'TGDConditionVariable',
                            'TGDOperatorIntegerCompare', 'TGDConditionStrategicIsPlayerTurn',
                            'TGDDescriptorEncapsuleCutscene',
                            'TGDDescriptorCutscenePlayDialogList',
                            'TGDDescriptorCutsceneDialog',
                            'TGDDescriptorCutsceneTextComponent'])
                    self.assertEqual(target_script_path(script_path, SCENARIO, TARGET),
                                     script_path.replace(SCENARIO, TARGET))
                    deployment = {'id': 'layout-test', 'side': 'nato',
                                  'frozenTurns': 2, 'actionPoints': 3}
                    compiled = {'original_scenario': SCENARIO, 'source_script_path': script_path,
                                'identity': {'scenario': TARGET}, 'snapshot': str(snapshot),
                                'camp_by_side': {'nato': 0, 'pact': 1},
                                'frozen_deployments': [deployment]}
                    result = add_native_frozen(original[script_path], original[script_path], compiled)
                    self.assertEqual(len(result['report']), 1)
                    _, graph = decode(result['script'])
                    spawn_tag = result['report'][0]['spawn_tag']
                    tag_id = next(i for i, path in graph['exports'].items() if path == spawn_tag)
                    self.assertEqual(tag_guid(graph['objects'][tag_id]),
                                     result['report'][0]['spawn_guid'])
                    verify_native_frozen(result['script'], None, result['report'])
                    self.assertIsNone(ai_creation_adapter(SCENARIO, 'unknown'))
                    self.assertIsNone(turn_event_adapter(SCENARIO, 'unknown'))


if __name__ == '__main__':
    unittest.main()
