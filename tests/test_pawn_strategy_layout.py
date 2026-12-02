import json
import os
from pathlib import Path
import re
import struct
import tempfile
import unittest
from unittest.mock import patch
import uuid

import yaml

from warno_ag.authoring import compile_campaign
from warno_ag.cndf import decode
from warno_ag.pawn import authored_pawn, pawn_strategy_contract, pawn_visual, scale_support_radius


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


def _prop(name, value):
    return {'property_name': name, 'value': value}


def _pawn_graph_from_authored_blocks(compiled, namespace, *, layout):
    objects = []
    exports = {}
    movement_ids = {}
    role_codes = {'fighter': 0, 'auxiliary_support': 1, 'air_support': 2, 'ground_support': 3}

    def add_object(class_name, properties, *, is_top_object=False, export_path=None):
        object_id = len(objects)
        objects.append({
            'id': object_id,
            'class': class_name,
            'is_top_object': is_top_object,
            'properties': properties,
        })
        if export_path is not None:
            exports[object_id] = export_path
        return object_id

    def movement_module(movement_name):
        if movement_name not in movement_ids:
            props = []
            if layout == '.ndfbin':
                props.append(_prop('_ShortDatabaseName', {'value': 'StrategicMovementDescriptor_' + movement_name}))
            movement_ids[movement_name] = add_object(
                'TStrategicMovementModuleDescriptor',
                props,
                is_top_object=True,
                export_path='$/GFX/Pawn/StrategicMovementDescriptor_' + movement_name,
            )
        return movement_ids[movement_name]

    emitted_blocks = {}
    for row in compiled['battalions']:
        oob = row.get('oob')
        if not oob or 'strategic' not in oob:
            continue
        block, _ = authored_pawn(oob, namespace)
        emitted_blocks[row['id']] = block
        strategy = oob['strategic']
        visual, icon, texture_name = pawn_visual(oob)
        support = strategy.get('support')
        movement_match = re.search(r'~/StrategicMovementDescriptor_(\w+)', block)
        movement_name = movement_match.group(1)
        tag_match = re.search(r'TTagsModuleDescriptor\(TagSet = \[([^\]]*)\]\)', block)
        tags = re.findall(r'"([^"]+)"', tag_match.group(1))
        order_match = re.search(r'TOrderableModuleDescriptor\(UnlockableOrders = \[([^\]]*)\]\)', block)
        order_map = {'EOrderType/Move': 23, 'EOrderType/FortifyAntiAir': 15}
        orders = [order_map[token.strip()] for token in order_match.group(1).split(',') if token.strip()]
        battle_props = [
            _prop('CanBeInitialTarget', {'value': True}),
            _prop('HasZoneOfControl', {'value': True}),
            _prop('BattleRole', {'value': role_codes[strategy['battle_role']]}),
        ]
        for field_name in ('AirDenyRadiusInAPCase', 'BattleSupportRadiusInAPCase'):
            match = re.search(field_name + r'\s*=\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)', block)
            if match:
                packed_float = struct.unpack('<f', struct.pack('<f', float(match.group(1))))[0]
                battle_props.append(_prop(field_name, {'value': packed_float}))
        if support:
            icon = 'AA' if support['kind'] == 'air_defence' else 'howitzer'
        texture_id = add_object('TBUCKToolAlternativeValues', [
            _prop('Values', {'items': [
                {'value': 'Texture_STRATEGIC_RTS_H_' + icon},
                {'value': 'Texture_STRATEGIC_' + icon},
            ]}),
        ])
        module_ids = [
            add_object('TTagsModuleDescriptor', [_prop('TagSet', {'items': [{'value': tag} for tag in tags]})]),
            add_object('TApparenceModuleDescriptor', [
                _prop('Depiction', {'value': '$/GFX/Depiction/Gfx_' + visual}),
                _prop('BlackHoleKey', {'value': oob['id']}),
            ]),
            add_object('TInfluenceMapModuleDescriptor', []),
            add_object('TStrategicLabelModuleDescriptor', [_prop('BackgroundTexture', {'object_id': texture_id})]),
            add_object('TOrderableModuleDescriptor', [_prop('UnlockableOrders', {'items': [{'value': code} for code in orders]})]),
            add_object('TStrategicBattleModuleDescriptor', battle_props),
            movement_module(movement_name),
            add_object('TPawnUIModuleDescriptor', [_prop('ProdMenuTexture', {'value': texture_name})]),
        ]
        add_object(
            'TEntityDescriptor',
            [_prop('ModulesDescriptors', {'items': [{'object_id': module_id} for module_id in module_ids]})],
            is_top_object=True,
            export_path='$/GFX/Pawn/' + row['unit_export'],
        )
    return {'objects': objects, 'exports': exports}, emitted_blocks


class SupportRadiusScaleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / 'campaign'
        (self.source / 'battalions').mkdir(parents=True)
        self.profile = self.source / 'profile.yaml'
        self.pack_signatures = {
            'Descriptor_StrategicPack_TestTank': {
                'unit': '$/GFX/Unit/Descriptor_Unit_TestTank',
                'transport': '',
                'experience': 1,
                'number': 1,
            },
        }
        self._write_base_campaign()

    def _write_yaml(self, relative, payload):
        path = self.source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding='utf-8')

    def _battalion(self, identifier, side, country, name, strategy):
        return {
            'id': identifier,
            'side': side,
            'definition': {
                'country': country,
                'name': name,
                'organization': 'Test Brigade',
                'strategic': strategy,
                'companies': [{
                    'id': 'c1',
                    'name': 'Company 1',
                    'hq': False,
                    'platoons': [{
                        'id': 'p1',
                        'name': 'Platoon 1',
                        'hq': False,
                        'units': [{'type': 'TestTank', 'count': 4}],
                    }],
                }],
            },
        }

    def _write_base_campaign(self):
        self._write_yaml('campaign.yaml', {
            'schema': 1,
            'id': 'scale_test',
            'template': 'scale_profile',
            'title': {'en': 'Scale Test', 'ru': 'NA'},
            'summary': {'en': 'Scale summary', 'ru': 'NA'},
            'turns': 10,
            'date': [1989, 7, 1, 0],
            'score_to_win': 100,
            'sides': {
                'nato': {'countries': ['US'], 'playable': True},
                'pact': {'countries': ['SOV'], 'playable': True},
            },
        })
        self._write_yaml('profile.yaml', {
            'schema': 1,
            'id': 'scale_profile',
            'registration': 'dynamic',
            'template': {'name': 'bruderkrieg'},
            'bounds': [0, 0, 1310720, 1310720],
            'capacity': {
                'initial_per_side': 0,
                'flags': 0,
                'influence_sources': 0,
                'labels': 0,
                'runtime_positions': 0,
            },
            'slots': {
                'spawns': {'nato': [], 'pact': []},
                'flags': [],
                'influence_sources': [],
                'labels': [],
                'runtime_positions': [],
            },
            'script': {'root': 0, 'campaign_content': 0, 'launch': 0},
            'battalion_catalog': {},
            'event_images': {},
        })
        self._write_yaml('map.yaml', {
            'schema': 1,
            'flags': [{
                'id': 'alpha',
                'position': [200000, 200000],
                'initial_owner': 'nato',
                'capture_score': 100,
                'hold_score': 0,
                'name': {'en': 'Alpha', 'ru': 'NA'},
            }],
            'influence_sources': [{
                'side': 'nato',
                'position': [200000, 200000],
                'value': 10,
            }],
            'labels': [],
        })
        battalions = [
            self._battalion('nato_armor', 'nato', 'US', 'NATO Armor', {
                'type': 'mechanized',
                'battle_role': 'fighter',
                'visual': 'west_german_armor',
            }),
            self._battalion('nato_aa', 'nato', 'US', 'NATO Hawk', {
                'type': 'mechanized',
                'battle_role': 'auxiliary_support',
                'visual': 'west_german_infantry',
                'support': {'kind': 'air_defence', 'radius_ap': 12},
            }),
            self._battalion('pact_sa11', 'pact', 'SOV', 'Pact SA11', {
                'type': 'mechanized',
                'battle_role': 'auxiliary_support',
                'visual': 'east_german_infantry',
                'support': {'kind': 'air_defence', 'radius_ap': 25},
            }),
            self._battalion('pact_arty', 'pact', 'SOV', 'Pact Artillery', {
                'type': 'mechanized',
                'battle_role': 'ground_support',
                'visual': 'east_german_armor',
                'support': {'kind': 'artillery', 'radius_ap': 12},
            }),
            self._battalion('nato_arty', 'nato', 'US', 'NATO Artillery', {
                'type': 'mechanized',
                'battle_role': 'ground_support',
                'visual': 'west_german_armor',
                'support': {'kind': 'artillery', 'radius_ap': 3.5},
            }),
        ]
        self._write_yaml('battalions/forces.yaml', {'schema': 1, 'battalions': battalions})
        self._write_yaml('deployments.yaml', {
            'schema': 1,
            'deployments': [
                {'id': 'dep_nato_armor', 'battalion': 'nato_armor', 'side': 'nato',
                 'position': [100000, 100000], 'fatigue': 0, 'action_points': 12, 'frozen_turns': 0},
                {'id': 'dep_nato_aa', 'battalion': 'nato_aa', 'side': 'nato',
                 'position': [120000, 100000], 'fatigue': 0, 'action_points': 12, 'frozen_turns': 0},
                {'id': 'dep_pact_sa11', 'battalion': 'pact_sa11', 'side': 'pact',
                 'position': [300000, 300000], 'fatigue': 0, 'action_points': 12, 'frozen_turns': 0},
                {'id': 'dep_pact_arty', 'battalion': 'pact_arty', 'side': 'pact',
                 'position': [320000, 300000], 'fatigue': 0, 'action_points': 5, 'frozen_turns': 0},
                {'id': 'dep_nato_arty', 'battalion': 'nato_arty', 'side': 'nato',
                 'position': [140000, 100000], 'fatigue': 0, 'action_points': 5, 'frozen_turns': 0},
            ],
        })
        self._write_yaml('reinforcements.yaml', {'schema': 1, 'reinforcements': []})
        self._write_yaml('events.yaml', {'schema': 1, 'events': []})
        self._write_yaml('ai.yaml', {
            'schema': 1,
            'orders': [
                {'unit': 'dep_nato_armor', 'type': 'defend', 'target': 'alpha', 'start_turn': 1},
                {'unit': 'dep_nato_aa', 'type': 'hold', 'target': 'alpha', 'start_turn': 1},
                {'unit': 'dep_pact_sa11', 'type': 'hold', 'target': 'alpha', 'start_turn': 1},
                {'unit': 'dep_pact_arty', 'type': 'support', 'target': 'alpha', 'start_turn': 1},
                {'unit': 'dep_nato_arty', 'type': 'support', 'target': 'alpha', 'start_turn': 1},
            ],
        })

    def _compile(self):
        with patch('warno_ag.modgen.strategic_pack_signatures', return_value=self.pack_signatures):
            return compile_campaign(self.source, self.profile)

    def _base_georeference(self):
        return {
            'crs': 'EPSG:4326',
            'bounds_wgs84': [35.0, 32.0, 37.0, 34.0],
            'elevation_ceiling_m': 1200.0,
            'source_sha256': '0' * 64,
            'raster_origin': 'northwest',
        }

    def test_support_radii_scale_across_all_valid_map_scales(self):
        namespace = uuid.UUID('712f2b7e-6e84-50e5-985d-8929f37b83c7')
        expected_authored = {
            'nato_aa': ('air_defence', 'AirDenyRadiusInAPCase', 12, 12),
            'pact_sa11': ('air_defence', 'AirDenyRadiusInAPCase', 25, 12),
            'pact_arty': ('artillery', 'BattleSupportRadiusInAPCase', 12, 5),
            'nato_arty': ('artillery', 'BattleSupportRadiusInAPCase', 3.5, 5),
        }
        artillery_radii_by_scale = {
            'pact_arty': (12, 6.0, 4.0, 4.0, 4.0, 4.0),
            'nato_arty': (4.0,) * 6,
        }
        for scale in range(1, 7):
            with self.subTest(scale=scale):
                self._write_yaml('world.yaml', {
                    'schema': 'agf-world/v1',
                    'id': 'scale_world',
                    'georeference': {**self._base_georeference(), 'scale': scale},
                })
                compiled, report = self._compile()
                self.assertEqual(compiled['adapter']['map_scale'], scale)
                self.assertEqual(report['map_scale'], scale)
                by_id = {row['id']: row for row in compiled['battalions']}
                fighter = by_id['nato_armor']
                self.assertNotIn('support', fighter['oob']['strategic'])
                self.assertEqual(fighter['oob']['state']['action_points'], {'initial': 12, 'recovery': 12})
                expected_radii = {}
                for battalion_id, (kind, field_name, authored_radius, expected_ap) in expected_authored.items():
                    row = by_id[battalion_id]
                    self.assertEqual(row['definition']['strategic']['support']['radius_ap'], authored_radius)
                    support = row['oob']['strategic']['support']
                    self.assertEqual(set(support), {'kind', 'radius_ap'})
                    self.assertEqual(support['kind'], kind)
                    expected_radius = authored_radius if scale == 1 else authored_radius / scale
                    if kind == 'artillery':
                        expected_radius = artillery_radii_by_scale[battalion_id][scale - 1]
                    self.assertEqual(support['radius_ap'], expected_radius)
                    self.assertIs(type(support['radius_ap']), type(expected_radius))
                    expected_radii[battalion_id] = (field_name, float(expected_radius))
                    self.assertEqual(
                        row['oob']['state']['action_points'],
                        {'initial': expected_ap, 'recovery': expected_ap},
                    )
                for layout in ('.ndfbin', '.txn'):
                    graph, blocks = _pawn_graph_from_authored_blocks(compiled, namespace, layout=layout)
                    self.assertNotIn('AirDenyRadiusInAPCase', blocks['nato_armor'])
                    self.assertNotIn('BattleSupportRadiusInAPCase', blocks['nato_armor'])
                    for battalion_id, (field_name, expected_radius) in expected_radii.items():
                        self.assertIn(f'{field_name} = {expected_radius} ', blocks[battalion_id])
                    with patch('warno_ag.cndf.decode', return_value=(None, graph)):
                        contract_report = pawn_strategy_contract(b'', compiled, layout=layout)
                    self.assertEqual(set(contract_report), set(by_id))
                    if scale > 1:
                        sa11_row = by_id['pact_sa11']
                        sa11_export_id = next(
                            object_id for object_id, path in graph['exports'].items()
                            if path == '$/GFX/Pawn/' + sa11_row['unit_export']
                        )
                        pawn_obj = graph['objects'][sa11_export_id]
                        refs = next(prop['value']['items'] for prop in pawn_obj['properties']
                                    if prop['property_name'] == 'ModulesDescriptors')
                        battle_obj = next(
                            graph['objects'][ref['object_id']] for ref in refs
                            if graph['objects'][ref['object_id']]['class'] == 'TStrategicBattleModuleDescriptor'
                        )
                        unscaled_prop = next(
                            prop for prop in battle_obj['properties']
                            if prop['property_name'] == 'AirDenyRadiusInAPCase'
                        )
                        unscaled_prop['value']['value'] = float(25)
                        with patch('warno_ag.cndf.decode', return_value=(None, graph)):
                            with self.assertRaisesRegex(ValueError, 'Mismatched strategic pawn behavior'):
                                pawn_strategy_contract(b'', compiled, layout=layout)

    def test_legacy_campaigns_without_world_or_scale_use_scale_one(self):
        world_path = self.source / 'world.yaml'
        cases = (
            ('no_world_yaml', None),
            ('no_georeference', {'schema': 'agf-world/v1', 'id': 'legacy_world'}),
            ('null_georeference', {'schema': 'agf-world/v1', 'id': 'legacy_world', 'georeference': None}),
            ('no_scale_key', {
                'schema': 'agf-world/v1',
                'id': 'legacy_world',
                'georeference': self._base_georeference(),
            }),
        )
        for label, world_doc in cases:
            with self.subTest(case=label):
                if world_doc is None:
                    if world_path.exists():
                        world_path.unlink()
                else:
                    self._write_yaml('world.yaml', world_doc)
                compiled, report = self._compile()
                self.assertEqual(compiled['adapter']['map_scale'], 1)
                self.assertEqual(report['map_scale'], 1)
                by_id = {row['id']: row for row in compiled['battalions']}
                self.assertEqual(by_id['nato_aa']['oob']['strategic']['support']['radius_ap'], 12)
                self.assertIs(type(by_id['nato_aa']['oob']['strategic']['support']['radius_ap']), int)
                self.assertEqual(by_id['pact_sa11']['oob']['strategic']['support']['radius_ap'], 25)
                self.assertIs(type(by_id['pact_sa11']['oob']['strategic']['support']['radius_ap']), int)
                self.assertEqual(by_id['pact_arty']['oob']['strategic']['support']['radius_ap'], 12)
                self.assertIs(type(by_id['pact_arty']['oob']['strategic']['support']['radius_ap']), int)
                self.assertEqual(by_id['nato_arty']['oob']['strategic']['support']['radius_ap'], 4.0)
                self.assertIs(type(by_id['nato_arty']['oob']['strategic']['support']['radius_ap']), float)

    def test_compile_campaign_rejects_invalid_world_georeference_scale(self):
        for bad_scale in (0, -1, 7, 1.5, '4', True, False, None):
            with self.subTest(scale=bad_scale):
                self._write_yaml('world.yaml', {
                    'schema': 'agf-world/v1',
                    'id': 'bad_scale_world',
                    'georeference': {**self._base_georeference(), 'scale': bad_scale},
                })
                with self.assertRaisesRegex(ValueError, 'Map scale must be an integer from 1 to 6'):
                    self._compile()
        self._write_yaml('world.yaml', {
            'schema': 'agf-world/v1',
            'id': 'bad_geo_world',
            'georeference': 'not-a-mapping',
        })
        with self.assertRaisesRegex(ValueError, 'world.yaml georeference must be a mapping'):
            self._compile()

    def test_scale_support_radius_validation_and_exact_scale_one(self):
        self.assertEqual(scale_support_radius(12, 1), 12)
        self.assertIs(type(scale_support_radius(12, 1)), int)
        self.assertEqual(scale_support_radius(6.5, 1), 6.5)
        self.assertEqual(scale_support_radius(25, 4), 6.25)
        self.assertEqual(scale_support_radius(12, 3), 4.0)
        for bad_radius in (0, -5, 1000.1, float('nan'), float('inf'), '12', True):
            with self.subTest(radius=bad_radius):
                with self.assertRaises(ValueError):
                    scale_support_radius(bad_radius, 2)
        for bad_scale in (0, 7, 2.0, '2', False):
            with self.subTest(scale=bad_scale):
                with self.assertRaises(ValueError):
                    scale_support_radius(12, bad_scale)


if __name__ == '__main__':
    unittest.main()
