import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from warno_ag.cndf import decode
from warno_ag.pawn import pawn_strategy_contract


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = (
    ('.ndfbin', ROOT / 'artifacts/quantum1/build/official-output/Gen/NDF/GFX/Pawn.ndfbin',
     ROOT / 'artifacts/quantum1/compiled/campaign.compiled.json'),
    ('.txn', ROOT / 'artifacts/tropic-storm4/build/official-output/Gen/NDF/GFX/Pawn.txn',
     ROOT / 'artifacts/tropic-storm4/compiled/campaign.compiled.json'),
)


class PawnStrategyLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get('WARNO_GAME_ROOT'):
            raise unittest.SkipTest('Set WARNO_GAME_ROOT for installed-game layout checks')
        if any(not pawn.is_file() or not compiled.is_file()
               for _, pawn, compiled in OUTPUTS):
            raise unittest.SkipTest('Frozen 201602 and 210942 ModGen outputs are unavailable')
        cls.cases = []
        for suffix, pawn, compiled in OUTPUTS:
            raw = pawn.read_bytes()
            cls.cases.append((suffix, raw, decode(raw)[1],
                              json.loads(compiled.read_text(encoding='utf-8'))))

    @staticmethod
    def module(graph, row, class_name):
        pawn_path = '$/GFX/Pawn/' + row['unit_export']
        pawn_id, = [object_id for object_id, path in graph['exports'].items()
                    if path == pawn_path]
        pawn = graph['objects'][pawn_id]
        refs, = [prop['value']['items'] for prop in pawn['properties']
                 if prop['property_name'] == 'ModulesDescriptors']
        modules = [graph['objects'][ref['object_id']] for ref in refs]
        match, = [module for module in modules if module['class'] == class_name]
        return match

    def test_both_frozen_compiler_outputs_keep_strategic_contract(self):
        for suffix, raw, _, compiled in self.cases:
            with self.subTest(layout=suffix):
                result = pawn_strategy_contract(raw, compiled, layout=suffix)
                self.assertEqual(len(result), sum('strategic' in row.get('oob', {})
                                                  for row in compiled['battalions']))

    def test_210942_rejects_wrong_movement_export(self):
        suffix, raw, graph, compiled = self.cases[1]
        row = next(row for row in compiled['battalions']
                   if row.get('oob', {}).get('strategic', {}).get('type') == 'mechanized')
        movement = self.module(graph, row, 'TStrategicMovementModuleDescriptor')
        changed = {**graph, 'exports': dict(graph['exports'])}
        changed['exports'][movement['id']] = '$/GFX/Pawn/StrategicMovementDescriptor_wrong'
        with patch('warno_ag.cndf.decode', return_value=(None, changed)):
            with self.assertRaisesRegex(ValueError, 'Wrong strategic movement export'):
                pawn_strategy_contract(raw, {**compiled, 'battalions': [row]}, layout=suffix)

    def test_201602_requires_named_movement_property(self):
        suffix, raw, graph, compiled = self.cases[0]
        row = next(row for row in compiled['battalions']
                   if row.get('oob', {}).get('strategic', {}).get('type') == 'mechanized')
        movement = self.module(graph, row, 'TStrategicMovementModuleDescriptor')
        changed = {**graph, 'objects': list(graph['objects'])}
        changed['objects'][movement['id']] = {
            **movement, 'properties': [prop for prop in movement['properties']
                                       if prop['property_name'] != '_ShortDatabaseName']}
        with patch('warno_ag.cndf.decode', return_value=(None, changed)):
            with self.assertRaisesRegex(ValueError, 'Missing 201602 compiled module name'):
                pawn_strategy_contract(raw, {**compiled, 'battalions': [row]}, layout=suffix)

    def test_210942_rejects_ambiguous_airplane_order_config(self):
        suffix, raw, graph, compiled = self.cases[1]
        row = next(row for row in compiled['battalions']
                   if row.get('oob', {}).get('strategic', {}).get('type') == 'airplane')
        changed = {**graph, 'objects': list(graph['objects'])}
        changed['objects'].append({'id': len(changed['objects']),
                                   'class': 'TOrderConfigModuleDescriptor',
                                   'is_top_object': True, 'properties': []})
        with patch('warno_ag.cndf.decode', return_value=(None, changed)):
            with self.assertRaisesRegex(ValueError, 'Ambiguous strategic airplane order config'):
                pawn_strategy_contract(raw, {**compiled, 'battalions': [row]}, layout=suffix)


if __name__ == '__main__':
    unittest.main()
