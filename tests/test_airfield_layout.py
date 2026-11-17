import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from warno_ag.aviation import airfield_descriptor_contract
from warno_ag.cndf import decode


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = (
    ('.ndfbin', ROOT / 'artifacts/quantum1/build/official-output/Gen/NDF/GFX/Pawn.ndfbin',
     ROOT / 'artifacts/quantum1/compiled/campaign.compiled.json'),
    ('.txn', ROOT / 'artifacts/tropic-storm4/build/official-output/Gen/NDF/GFX/Pawn.txn',
     ROOT / 'artifacts/tropic-storm4/compiled/campaign.compiled.json'),
)


class AirfieldLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get('WARNO_GAME_ROOT'):
            raise unittest.SkipTest('Set WARNO_GAME_ROOT for installed-game layout checks')
        if any(not pawn.is_file() or not compiled.is_file() for _, pawn, compiled in OUTPUTS):
            raise unittest.SkipTest('Frozen 201602 and 210942 ModGen outputs are unavailable')
        cls.cases = []
        for suffix, pawn, compiled in OUTPUTS:
            raw = pawn.read_bytes()
            cls.cases.append((suffix, raw, decode(raw)[1],
                              json.loads(compiled.read_text(encoding='utf-8'))))

    @staticmethod
    def module(graph, row, kind):
        pawn_path = '$/GFX/Pawn/' + row['unit_export']
        pawn_id, = [object_id for object_id, path in graph['exports'].items()
                    if path == pawn_path]
        pawn = graph['objects'][pawn_id]
        refs, = [prop['value']['items'] for prop in pawn['properties']
                 if prop['property_name'] == 'ModulesDescriptors']
        module_id, = [ref['object_id'] for ref in refs
                      if graph['objects'][ref['object_id']]['class'] == kind]
        return pawn_id, module_id

    def test_both_compiled_layouts_keep_airfield_contract(self):
        for suffix, raw, _, compiled in self.cases:
            with self.subTest(layout=suffix):
                result = airfield_descriptor_contract(raw, compiled, layout=suffix)
                self.assertEqual(set(result), {row['id'] for row in compiled['aviation']['airfields']})

    def test_210942_rejects_wrong_shared_position_binding(self):
        suffix, raw, graph, compiled = self.cases[1]
        row = compiled['aviation']['airfields'][0]
        pawn_id, position_id = self.module(graph, row, 'TPositionModuleDescriptor')
        changed = {**graph, 'objects': list(graph['objects'])}
        changed['objects'].append({**graph['objects'][position_id], 'id': len(changed['objects'])})
        pawn = graph['objects'][pawn_id]
        properties = list(pawn['properties'])
        index = next(i for i, prop in enumerate(properties)
                     if prop['property_name'] == 'ModulesDescriptors')
        refs = list(properties[index]['value']['items'])
        ref_index = next(i for i, ref in enumerate(refs) if ref['object_id'] == position_id)
        refs[ref_index] = {**refs[ref_index], 'object_id': len(graph['objects'])}
        properties[index] = {**properties[index], 'value': {**properties[index]['value'], 'items': refs}}
        changed['objects'][pawn_id] = {**pawn, 'properties': properties}
        with patch('warno_ag.cndf.decode', return_value=(None, changed)):
            with self.assertRaisesRegex(ValueError, 'standard module binding mismatch'):
                airfield_descriptor_contract(raw, {**compiled, 'aviation': {'airfields': [row]}},
                                             layout=suffix)

    def test_210942_rejects_changed_building_shape(self):
        suffix, raw, graph, compiled = self.cases[1]
        row = compiled['aviation']['airfields'][0]
        _, building_id = self.module(graph, row, 'TWargameBuildingModuleDescriptor')
        building = graph['objects'][building_id]
        changed = {**graph, 'objects': list(graph['objects'])}
        changed['objects'][building_id] = {
            **building, 'properties': [
                {**prop, 'value': {**prop['value'], 'value': [0.0, 0.0, 0.0]}}
                if prop['property_name'] == 'BoundingBoxMinInLBU' else prop
                for prop in building['properties']],
        }
        with patch('warno_ag.cndf.decode', return_value=(None, changed)):
            with self.assertRaisesRegex(ValueError, 'module shape mismatch'):
                airfield_descriptor_contract(raw, {**compiled, 'aviation': {'airfields': [row]}},
                                             layout=suffix)

    def test_201602_keeps_named_module_requirement(self):
        suffix, raw, graph, compiled = self.cases[0]
        row = compiled['aviation']['airfields'][0]
        _, position_id = self.module(graph, row, 'TPositionModuleDescriptor')
        position = graph['objects'][position_id]
        changed = {**graph, 'objects': list(graph['objects'])}
        changed['objects'][position_id] = {
            **position, 'properties': [prop for prop in position['properties']
                                       if prop['property_name'] != '_ShortDatabaseName'],
        }
        with patch('warno_ag.cndf.decode', return_value=(None, changed)):
            with self.assertRaisesRegex(ValueError, 'Airfield property mismatch'):
                airfield_descriptor_contract(raw, {**compiled, 'aviation': {'airfields': [row]}},
                                             layout=suffix)


if __name__ == '__main__':
    unittest.main()
