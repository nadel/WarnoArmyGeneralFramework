import json
import os
from pathlib import Path
import unittest

from warno_ag.archives import pack_v3, read_directory, repack_v3
from warno_ag.cndf import decode, rebuild_objects
from warno_ag.current_campaign import (
    SCENARIO, _casualty_contract, _choice_event_contract, _definition_contract,
    _initial_ai_contract, build_current_definition, patch_210942_runtime_transactions,
)
from warno_ag.identity import patch_identity
from warno_ag.scenario_layout import SCENARIO as SOURCE_SCENARIO
from warno_ag.scenario_layout import require_direct_transaction_load
from warno_ag.storage import sha256


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'warno_ag/data/native-adapter.json'
RECIPE = ROOT / 'warno_ag/data/localisation-compatibility.json'


def dictionary_keys():
    recipe = json.loads(RECIPE.read_text(encoding='utf-8'))
    return {bytes.fromhex(value) for category in recipe['categories'].values()
            for values in category.values() for value in values}


def payloads(raw):
    header, entries, _ = read_directory(raw)
    return {entry.path:raw[header.file_offset + entry.offset:
                           header.file_offset + entry.offset + entry.size]
            for entry in entries}


class CurrentDefinitionLayoutTests(unittest.TestCase):
    def source(self, revision):
        root = os.environ.get('WARNO_GAME_ROOT')
        if not root:
            self.skipTest('Set WARNO_GAME_ROOT to test installed Definition archives')
        return (Path(root) / 'Data/PC' / revision / 'Scenarios' /
                f'{SOURCE_SCENARIO}_Definition.dat')

    def test_both_pinned_layouts_clone_and_validate(self):
        for revision, count in (('201602', 10), ('210942', 15), ('211352', 15), ('212400', 15)):
            with self.subTest(revision=revision):
                source = self.source(revision)
                original = source.read_bytes()
                output, report = build_current_definition(source, CONFIG, dictionary_keys())
                self.assertEqual(source.read_bytes(), original)
                self.assertEqual(len(payloads(output)), count)
                expected_layout = '210942' if revision in ('211352', '212400') else revision
                self.assertEqual(_definition_contract(output)['revision'], expected_layout)
                round_tripped = pack_v3(payloads(output))
                self.assertEqual(payloads(round_tripped), payloads(output))
                self.assertEqual(_definition_contract(round_tripped)['revision'], expected_layout)
                self.assertEqual(_casualty_contract(output)['casualty_actions'], 2)
                self.assertEqual(_choice_event_contract(output)['event_branches'], 4)
                self.assertEqual(_initial_ai_contract(output)['strategic_ai_turn_controllers'], 2)
                self.assertEqual(report['scenario_name'], SCENARIO)
                if revision in ('210942', '211352', '212400'):
                    self.assertEqual(report['companion_resources_preserved'], 10)
                    original_resources = payloads(original)
                    cloned_resources = payloads(output)
                    for name, data in original_resources.items():
                        if name.endswith(('.dbg', '.txn.tag')):
                            self.assertEqual(cloned_resources[name.replace(SOURCE_SCENARIO, SCENARIO)], data)
                    for kind, target in (('ScenarioInfo', 'ScenarioLoader'),
                                         ('ScenarioLoader', 'GDScript')):
                        graph = decode(cloned_resources[
                            f'NDF/Scenarios/{SCENARIO}/{kind}.txn'])[1]
                        require_direct_transaction_load(
                            graph, f'Scenarios/{SCENARIO}/{target}.txn')

    def test_packed_210942_definition_can_be_repaired_without_changing_other_resources(self):
        for revision in ('210942', '212400'):
            with self.subTest(revision=revision):
                source = self.source(revision).read_bytes()
                original_graph = decode(payloads(source)[
                    f'NDF/Scenarios/{SOURCE_SCENARIO}/ScenarioInfo.txn'])[1]
                with self.assertRaisesRegex(ValueError, 'still generates'):
                    require_direct_transaction_load(
                        original_graph, f'Scenarios/{SOURCE_SCENARIO}/ScenarioLoader.txn')
                patched = patch_210942_runtime_transactions(source, SOURCE_SCENARIO)
                before, after = payloads(source), payloads(patched)
                self.assertEqual(set(before), set(after))
                changed = {name for name in before if before[name] != after[name]}
                self.assertEqual(changed, {
                    f'NDF/Scenarios/{SOURCE_SCENARIO}/{kind}.txn'
                    for kind in ('ScenarioInfo', 'ScenarioLoader')})
                for kind, target in (('ScenarioInfo', 'ScenarioLoader'),
                                     ('ScenarioLoader', 'GDScript')):
                    graph = decode(after[f'NDF/Scenarios/{SOURCE_SCENARIO}/{kind}.txn'])[1]
                    require_direct_transaction_load(
                        graph, f'Scenarios/{SOURCE_SCENARIO}/{target}.txn')

    def test_210942_validator_rejects_missing_companion_and_loader_path(self):
        output, _ = build_current_definition(self.source('210942'), CONFIG, dictionary_keys())
        resources = payloads(output)
        tag = f'NDF/Scenarios/{SCENARIO}/ScenarioLoader.txn.tag'
        del resources[tag]
        with self.assertRaisesRegex(ValueError, 'required companion'):
            _definition_contract(pack_v3(resources))

        path = f'NDF/Scenarios/{SCENARIO}/ScenarioLoader.txn'
        loader = payloads(output)[path]
        modified, _ = patch_identity(loader, {
            'source_sha256':sha256(loader),
            'strings':[{'table':'strings',
                        'expected':f'Scenarios/{SCENARIO}/GDScript.txn',
                        'value':f'Scenarios/{SOURCE_SCENARIO}/GDScript.txn'}],
            'properties':[],
        })
        with self.assertRaisesRegex(ValueError, 'transaction dependency'):
            _definition_contract(repack_v3(output, {path:modified}))

    def test_210942_validator_rejects_wrong_direct_load_target(self):
        output, _ = build_current_definition(self.source('210942'), CONFIG, dictionary_keys())
        path = f'NDF/Scenarios/{SCENARIO}/ScenarioInfo.txn'
        document, graph = decode(payloads(output)[path])
        direct = next(obj for obj in graph['objects'] if obj['id'] == 2)
        self.assertEqual(direct['class'], 'TClusterLoadTransaction')
        next(prop for prop in direct['properties'] if prop['property_name'] == 'Transaction')\
            ['value']['object_id'] = 7
        changed = rebuild_objects(document, graph)
        with self.assertRaisesRegex(ValueError, 'direct transaction load'):
            _definition_contract(repack_v3(output, {path: changed}))


if __name__ == '__main__':
    unittest.main()
