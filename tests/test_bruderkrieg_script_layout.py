import copy
import os
from pathlib import Path
import unittest

from warno_ag.bruderkrieg_script_layout import (
    PINNED_SCRIPT_CLASSES, script_object_id, script_revision, set_tag_guid, tag_guid,
)
from warno_ag.cndf import decode, rebuild_objects
from warno_ag.archives import read_directory
from warno_ag.game_resources import ResourceSet
from warno_ag.scenario_layout import SCENARIO, ScenarioLayout


class BruderkriegScriptLayoutTests(unittest.TestCase):
    def test_installed_script_positions_and_guid_round_trip(self):
        root = os.environ.get('WARNO_GAME_ROOT')
        if not root:
            self.skipTest('Set WARNO_GAME_ROOT to test installed Definition archives')
        data_root = Path(root) / 'Data/PC'
        for revision in ('201602', '210942'):
            with self.subTest(revision=revision):
                archive = data_root / revision / 'Scenarios' / f'{SCENARIO}_Definition.dat'
                resources = ResourceSet.archive(archive)
                layout = ScenarioLayout(revision)
                raw = resources.read(layout.resource_path('GDScript'))
                document, graph = decode(raw)
                self.assertEqual(script_revision(graph), revision)
                for old_id, old_class in PINNED_SCRIPT_CLASSES.items():
                    expected_class = ('TGDDescriptorLaunchEffetMap'
                                      if revision == '210942' and old_id == 282 else old_class)
                    actual_id = script_object_id(graph, old_id, expected_class)
                    self.assertEqual(actual_id, old_id if revision == '201602'
                                     else old_id + (2 if old_id <= 287 else 3))
                tags = [obj for obj in graph['objects'] if obj['class'] == 'TGDTagUnitGroup']
                before = tag_guid(tags[0])
                modified = copy.deepcopy(graph)
                target = modified['objects'][tags[0]['id']]
                after = '0123456789abcdeffedcba9876543210'
                set_tag_guid(target, after)
                changed = rebuild_objects(document, modified)
                _, reread = decode(changed)
                self.assertEqual(tag_guid(reread['objects'][target['id']]), after)
                self.assertEqual(tag_guid(tags[0]), before)
                with self.assertRaisesRegex(ValueError, 'expected TGDVariableInteger'):
                    script_object_id(graph, 290, 'TGDVariableInteger')

    def test_210942_campaign_rules_edit_pins_source_and_values(self):
        root = os.environ.get('WARNO_GAME_ROOT')
        if not root:
            self.skipTest('Set WARNO_GAME_ROOT to test installed Definition archives')
        from warno_ag.current_campaign import (
            NEW_REINFORCEMENTS, _patch_210942_script_rules, _property,
        )
        archive = (Path(root) / 'Data/PC/210942/Scenarios' /
                   f'{SCENARIO}_Definition.dat')
        resources = ResourceSet.archive(archive)
        raw = resources.read(ScenarioLayout('210942').resource_path('GDScript'))
        edited = _patch_210942_script_rules(raw)
        self.assertNotEqual(edited, raw)
        _, graph = decode(edited)
        production, = (obj for obj in graph['objects']
                       if obj['class'] == 'TGDDescriptorStrategicAddPossibleProduction')
        unlock = graph['objects'][_property(production, 'UnlockAtTurnVariable')['object_id']]
        self.assertEqual(_property(unlock, 'Value')['value'], 2)
        self.assertEqual([item['value'] for item in _property(production, 'Pawns')['items']],
                         list(NEW_REINFORCEMENTS))
        with self.assertRaisesRegex(ValueError, 'source fingerprint mismatch'):
            _patch_210942_script_rules(edited)

    def test_210942_definition_edit_keeps_all_companions(self):
        root = os.environ.get('WARNO_GAME_ROOT')
        if not root:
            self.skipTest('Set WARNO_GAME_ROOT to test installed Definition archives')
        from warno_ag.current_campaign import edit_210942_definition
        archive = (Path(root) / 'Data/PC/210942/Scenarios' /
                   f'{SCENARIO}_Definition.dat')
        edited, report = edit_210942_definition(archive)
        original = archive.read_bytes()
        old_header, old_entries, _ = read_directory(original)
        new_header, new_entries, _ = read_directory(edited)
        self.assertEqual([entry.path for entry in old_entries],
                         [entry.path for entry in new_entries])
        script = ScenarioLayout('210942').resource_path('GDScript')
        for old, new in zip(old_entries, new_entries):
            if old.path != script:
                self.assertEqual(
                    original[old_header.file_offset + old.offset:
                             old_header.file_offset + old.offset + old.size],
                    edited[new_header.file_offset + new.offset:
                           new_header.file_offset + new.offset + new.size])
        self.assertEqual(report['revision'], '210942')
        self.assertEqual(report['casualty_actions'], 2)
        self.assertEqual(report['choice_branches'], 4)


if __name__ == '__main__':
    unittest.main()
