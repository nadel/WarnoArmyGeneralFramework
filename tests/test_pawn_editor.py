"""Roster integrity, safe campaign saves and desktop editor interactions."""
import copy
import csv
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import yaml

from warno_ag.pawn_project import (
    PawnProject, UnitCatalog, battalion_id, display_name, first_available_ordinal_name, set_name,
)
from warno_ag.pawn_editor import PawnEditor, battalion_units, common_map_model, support_from_fields


class SupportFieldsTests(unittest.TestCase):
    def test_artillery_and_air_defence_use_explicit_strategic_ap_radius(self):
        self.assertEqual(support_from_fields('artillery', '10'),
                         {'kind': 'artillery', 'radius_ap': 10})
        self.assertEqual(support_from_fields('air_defence', '6.5'),
                         {'kind': 'air_defence', 'radius_ap': 6.5})
        self.assertIsNone(support_from_fields('', '  '))

    def test_support_fields_reject_incomplete_and_invalid_values(self):
        for kind, radius in (('', '6'), ('artillery', ''), ('air_defence', '0'),
                             ('artillery', '1001'), ('air_defence', 'nan'),
                             ('artillery', 'inf'), ('artillery', 'far'), ('other', '10')):
            with self.subTest(kind=kind, radius=radius), self.assertRaises(ValueError):
                support_from_fields(kind, radius)


class OrdinalNameTests(unittest.TestCase):
    def test_numeric_styles_use_first_gap_and_correct_ordinal_suffix(self):
        names = ['1st Company', '3 Company', '1st Tank Company']
        self.assertEqual(first_available_ordinal_name('9th Company', names), '2nd Company')
        self.assertEqual(first_available_ordinal_name('9 Company', names), '2 Company')
        self.assertEqual(first_available_ordinal_name('3rd Company', []), '1st Company')
        self.assertEqual(first_available_ordinal_name('11th Company',
                         [f'{number} Company' for number in range(1, 11)]), '11th Company')

    def test_letter_style_and_nonordinal_names(self):
        self.assertEqual(first_available_ordinal_name('C Company', ['A Company', 'C Company']), 'B Company')
        self.assertEqual(first_available_ordinal_name('C Company', []), 'A Company')
        self.assertEqual(first_available_ordinal_name('HQ Company', ['HQ Company']), 'HQ Company')
        self.assertEqual(first_available_ordinal_name('a company', []), 'a company')


class PawnFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.campaign = self.folder / 'campaign'
        self.catalog_folder = self.folder / 'catalog'
        (self.campaign / 'battalions').mkdir(parents=True)
        self.catalog_folder.mkdir()
        with (self.catalog_folder / 'units.csv').open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(('id', 'name_en', 'category', 'tags'))
            writer.writerows((('Tank_US', 'ABRAMS', 'vehicle', 'Armor,GroundUnits'),
                              ('Rifle_US', 'RIFLES', 'infantry', 'Infanterie,GroundUnits'),
                              ('Truck_US', 'TRUCK', 'vehicle', ''),
                              ('Howitzer_US', 'TOWED HOWITZER', 'vehicle', 'Artillerie,Unite_transportable'),
                              ('Jet_US', 'FIGHTER', 'airplane', 'AirUnits'),
                              ('Tank_SOV', 'TANK', 'vehicle', 'Armor,GroundUnits'),
                              ('Jet_SOV', 'FIGHTER', 'airplane', 'AirUnits'),
                              ('Mystery_XX', 'UNKNOWN COALITION', 'vehicle', '')))
        with (self.catalog_folder / 'packs.csv').open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(('id', 'unit', 'transport', 'experience', 'number'))
            writer.writerows((('tank_us', 'Tank_US', '', 1, 1), ('rifle_us', 'Rifle_US', 'Truck_US', 1, 1),
                              ('tank_sov', 'Tank_SOV', '', 1, 1), ('jet_us', 'Jet_US', '', 1, 1),
                              ('jet_sov', 'Jet_SOV', '', 1, 1), ('fob_us', 'FOB_US', '', 1, 1)))
        def battalion(identifier, side='nato', air=False):
            unit = ('Jet_' if air else 'Tank_') + ('US' if side == 'nato' else 'SOV')
            pack = ('jet_' if air else 'tank_') + ('us' if side == 'nato' else 'sov')
            strategy = {'type': 'airplane' if air else 'mechanized',
                        'battle_role': 'air_support' if air else 'fighter', 'visual': {'unit': unit}}
            if air:
                strategy['aircraft_role'] = 'fighter'
            return {'id': identifier, 'side': side, 'definition': {
                'country': 'US' if side == 'nato' else 'SOV', 'name': identifier,
                'name_text': {'en': identifier, 'ru': 'NA'}, 'organization': 'Brigade',
                'organization_text': {'en': 'Brigade', 'ru': 'NA'}, 'strategic': strategy,
                'companies': [{'id': 'c1', 'name': 'Company', 'hq': False,
                               'platoons': [{'id': 'p1', 'name': 'Platoon', 'hq': False,
                                             'units': [{'type': pack, 'count': 3}]}]}]}}
        self.write('campaign.yaml', {'schema': 1, 'turns': 20})
        self.write('battalions/forces.yaml', {'schema': 1, 'battalions': [
            battalion('blue'), battalion('blue_two'), battalion('red', 'pact'),
            battalion('blue_air', air=True), battalion('red_air', 'pact', True)]})
        self.write('packs.yaml', {'schema': 1, 'packs': []})
        self.write('aviation.yaml', {'schema': 1, 'airfields': [
            {'id': 'blue_base', 'side': 'nato', 'country': 'US', 'position': [1, 2], 'name': {'en': 'Blue', 'ru': 'NA'}},
            {'id': 'red_base', 'side': 'pact', 'country': 'SOV', 'position': [3, 4], 'name': {'en': 'Red', 'ru': 'NA'}}],
            'wings': [{'battalion': 'blue_air', 'airfield': 'blue_base', 'available': {'turn': 1}},
                      {'battalion': 'red_air', 'airfield': 'red_base', 'available': {'turn': 1}}]})
        self.write('deployments.yaml', {'schema': 1, 'deployments': [
            {'id': 'dep_blue', 'battalion': 'blue', 'side': 'nato', 'position': [4, 5], 'fatigue': 2},
            {'id': 'dep_blue_two', 'battalion': 'blue_two', 'side': 'nato', 'position': [6, 7]},
            {'id': 'dep_red', 'battalion': 'red', 'side': 'pact', 'position': [8, 9]}]})
        self.write('ai.yaml', {'schema': 1, 'orders': [{'unit': 'dep_blue', 'type': 'defend'},
                                                      {'unit': 'other', 'type': 'hold'}]})
        self.write('events.yaml', {'schema': 1, 'events': [
            {'id': 'blue_choice', 'side': 'nato', 'trigger': {'turn': 3}, 'choices': [{}, {}]},
            {'id': 'red_choice', 'side': 'pact', 'trigger': {'turn': 3}, 'choices': [{}]}]})
        self.write('localization.yaml', {'schema': 1, 'source_language': 'en',
                                         'translations': {'fr': {'Brigade': 'Existing'}, 'de': {}}})
        self.catalog = UnitCatalog(self.catalog_folder)
        self.project = PawnProject(self.campaign, self.catalog)

    def write(self, filename, value):
        (self.campaign / filename).write_text(yaml.safe_dump(value, sort_keys=False), encoding='utf-8')

    def extend_nation_catalog(self):
        with (self.catalog_folder / 'units.csv').open('a', encoding='utf-8', newline='') as stream:
            csv.writer(stream).writerows((
                ('Rifles_Dragon_NL', 'DRAGON RIFLES', 'infantry', 'Infanterie'),
                ('Truck_NL', 'DUTCH TRUCK', 'vehicle', ''),
                ('A6E_Intruder_NL', 'INTRUDER', 'airplane', 'AirUnits'),
                ('Tank_DDR', 'EAST GERMAN TANK', 'vehicle', 'Armor'),
                ('Truck_DDR', 'EAST GERMAN TRUCK', 'vehicle', '')))
        with (self.catalog_folder / 'packs.csv').open('a', encoding='utf-8', newline='') as stream:
            csv.writer(stream).writerows((
                ('rifle_nl', 'Rifles_Dragon_NL', 'Truck_NL', 1, 1),
                ('tank_ddr', 'Tank_DDR', 'Truck_DDR', 1, 1)))
        return UnitCatalog(self.catalog_folder)

    def extend_weapon_team_catalog(self):
        # WARNO catalogs classify these crew-served infantry teams as vehicles.
        with (self.catalog_folder / 'units.csv').open('a', encoding='utf-8', newline='') as stream:
            csv.writer(stream).writerows((
                ('HMGteam_M60_US', 'M60 7,62mm', 'vehicle', 'Crew,GroundUnits,Infanterie,Unite'),
                ('HMGteam_AGS17_SOV', 'PLAMYA 30mm', 'vehicle', 'Crew,GroundUnits,Infanterie,Unite'),
                ('Truck_SOV', 'SOVIET TRUCK', 'vehicle', 'Transport')))
        with (self.catalog_folder / 'packs.csv').open('a', encoding='utf-8', newline='') as stream:
            csv.writer(stream).writerows((
                ('m60_team', 'HMGteam_M60_US', 'Truck_US', 1, 1),
                ('plamya_team', 'HMGteam_AGS17_SOV', 'Truck_SOV', 1, 1)))
        return UnitCatalog(self.catalog_folder)

    def extend_stock_fob_catalog(self):
        with (self.catalog_folder / 'packs.csv').open('a', encoding='utf-8', newline='') as stream:
            csv.writer(stream).writerows((
                ('FOB_US_2', 'FOB_US', '', 2, 1),
                ('FOB_SOV_1', 'FOB_SOV', '', 1, 1),
                ('FOB_SOV_2', 'FOB_SOV', '', 2, 1)))
        return UnitCatalog(self.catalog_folder)


class PawnProjectTests(PawnFixture):
    def test_reorder_each_formation_level_and_roster_survives_save(self):
        project = self.project
        self.assertEqual(project.move((1,), (0,)), (0,))
        self.assertEqual([row['id'] for row in project.battalions[:3]],
                         ['blue_two', 'blue', 'red'])
        project.add((0,), 'nato', 'army', 'Second company')
        self.assertEqual(project.move((0, 1), (0, 0)), (0, 0))
        project.add((0, 0), 'nato', 'army', 'First platoon')
        project.add((0, 0), 'nato', 'army', 'Second platoon')
        self.assertEqual(project.move((0, 0, 1), (0, 0, 0)), (0, 0, 0))
        platoon = project.node((0, 0, 1))
        platoon['units'].extend(({'type': 'tank_us', 'count': 3},
                                 {'type': 'rifle_us', 'count': 2}))
        self.assertEqual(project.move((0, 0, 1, 1), (0, 0, 1, 0)), (0, 0, 1, 0))
        self.assertEqual([row['type'] for row in platoon['units']], ['rifle_us', 'tank_us'])
        project.save()
        reopened = PawnProject(self.campaign, self.catalog)
        self.assertEqual([row['id'] for row in reopened.battalions[:3]],
                         ['blue_two', 'blue', 'red'])
        self.assertEqual([row['name'] for row in reopened.node((0,))['definition']['companies']],
                         ['Second company', 'Company'])
        self.assertEqual([row['name'] for row in reopened.node((0, 0))['platoons']],
                         ['Second platoon', 'First platoon'])
        self.assertEqual([row['type'] for row in reopened.node((0, 0, 1))['units']],
                         ['rifle_us', 'tank_us'])

    def test_reorder_rejects_reparenting_and_cross_view_moves(self):
        project = self.project
        project.add((0,), 'nato', 'army', 'Second company')
        with self.assertRaisesRegex(ValueError, 'current parent'):
            project.move((0, 0, 0), (0, 1, 0))
        with self.assertRaisesRegex(ValueError, 'coalition'):
            project.move((0,), (2,))
        with self.assertRaisesRegex(ValueError, 'Army/Air'):
            project.move((0,), (3,))
        self.assertEqual([row['id'] for row in project.battalions[:3]],
                         ['blue', 'blue_two', 'red'])

    def test_reorder_battalions_across_force_files_preserves_references(self):
        extra = self.project.documents['battalions/forces.yaml']['battalions'].pop(1)
        self.write('battalions/forces.yaml', self.project.documents['battalions/forces.yaml'])
        self.write('battalions/extra.yaml', {'schema': 1, 'battalions': [extra]})
        project = PawnProject(self.campaign, self.catalog)
        self.assertEqual(project.move((0,), (1,), after=True), (1,))
        self.assertEqual([row['id'] for row in project.battalions],
                         ['blue', 'blue_two', 'red', 'blue_air', 'red_air'])
        project.save()
        reopened = PawnProject(self.campaign, self.catalog)
        self.assertEqual([row['id'] for row in reopened.battalions],
                         ['blue', 'blue_two', 'red', 'blue_air', 'red_air'])
        self.assertEqual(reopened.documents['deployments.yaml']['deployments'][0]['battalion'], 'blue')

    def test_new_battalion_records_automatic_map_model_preference(self):
        row = self.project.add((), 'nato', 'army', 'New battalion')
        self.assertTrue(row['definition']['map_model_auto'])
        self.project.save()
        reopened = PawnProject(self.campaign, self.catalog)
        self.assertTrue(reopened.battalions[-1]['definition']['map_model_auto'])
        from warno_ag.authoring import _load_battalions
        self.assertTrue(_load_battalions(self.campaign)[-1]['definition']['map_model_auto'])

    def test_automatic_map_model_tracks_dominant_unit_across_save(self):
        battalion = self.project.node((0,))
        self.project.set_unit((0, 0, 0), 'Rifle_US', 'Truck_US', count=5)
        editor = PawnEditor.__new__(PawnEditor)
        editor.project = self.project
        editor.auto_map_models = {id(battalion)}
        editor._sync_auto_map_model(battalion)
        self.assertEqual(battalion['definition']['strategic']['visual'], {'unit': 'Rifle_US'})
        self.assertTrue(battalion['definition']['map_model_auto'])
        self.project.save()
        reopened = PawnProject(self.campaign, self.catalog).node((0,))['definition']
        self.assertTrue(reopened['map_model_auto'])
        self.assertEqual(reopened['strategic']['visual'], {'unit': 'Rifle_US'})

    def test_battalion_summary_combines_units_and_transports_across_platoons(self):
        battalion = self.project.node((0,))
        battalion['definition']['companies'][0]['platoons'].append({
            'id': 'p2', 'name': 'Second platoon', 'hq': False,
            'units': [{'type': 'tank_us', 'count': 2}, {'type': 'rifle_us', 'count': 4}]})
        self.project.node((0, 0, 0))['units'].append({'type': 'rifle_us', 'count': 1})
        self.assertEqual(dict(battalion_units(self.project, battalion)), {
            ('Tank_US', None): 5, ('Rifle_US', 'Truck_US'): 5})
        self.assertEqual(list(battalion_units(self.project, battalion)),
                         [('Tank_US', None), ('Rifle_US', 'Truck_US')])
        self.assertEqual(common_map_model(self.project, battalion), 'Tank_US')
        battalion['definition']['companies'][0]['platoons'][1]['units'][1]['count'] = 6
        self.assertEqual(list(battalion_units(self.project, battalion)),
                         [('Rifle_US', 'Truck_US'), ('Tank_US', None)])
        self.assertEqual(common_map_model(self.project, battalion), 'Rifle_US')

    def test_stock_fob_picker_aliases_write_only_real_warno_packs(self):
        self.assertNotIn('FOB_US', self.catalog.picker_units)
        catalog = self.extend_stock_fob_catalog()
        self.assertEqual([row['name_en'] for row in catalog.search(
            'nato', text='farp', include_stock_fobs=True)], ['FOB/FARP_US'])
        self.assertEqual([row['name_en'] for row in catalog.search(
            'pact', text='FOB', include_stock_fobs=True)], ['FOB/FARP_SOV'])
        self.assertEqual(catalog.search('nato', text='farp'), [])  # Not a map model.
        project = PawnProject(self.campaign, catalog)
        project.set_unit((0, 0, 0), 'FOB_US', experience=2)
        project.set_unit((2, 0, 0), 'FOB_SOV', experience=1)
        self.assertEqual(project.node((0, 0, 0))['units'][-1], {'type': 'FOB_US_2', 'count': 1})
        self.assertEqual(project.node((2, 0, 0))['units'][-1], {'type': 'FOB_SOV_1', 'count': 1})
        with self.assertRaisesRegex(ValueError, 'available stock FOB pack'):
            project.set_unit((0, 0, 0), 'FOB_US', experience=1)
        with self.assertRaisesRegex(ValueError, 'army battalions'):
            project.set_unit((3, 0, 0), 'FOB_US', experience=2)
        self.assertEqual(project.documents['packs.yaml']['packs'], [])
        project.validate(complete=True)
        project.save()
        self.assertEqual(PawnProject(self.campaign, catalog).node((0, 0, 0))['units'][-1]['type'],
                         'FOB_US_2')

    def test_paste_claims_first_ordinal_at_each_hierarchy_level(self):
        p = self.project
        destination = p.add((), 'nato', 'army', 'Empty Battalion')
        destination_path = (p.battalions.index(destination),)
        set_name(p.node((0, 0)), '3rd Company')
        p.copy((0, 0))
        first = p.paste(destination_path, 'nato', 'army')
        second = p.paste(destination_path, 'nato', 'army')
        self.assertEqual((display_name(first), display_name(second)), ('1st Company', '2nd Company'))
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(first['name_text']['ru'], 'NA')

        set_name(p.node((0, 0, 0)), 'C Platoon')
        p.copy((0, 0, 0))
        first_platoon = p.paste((*destination_path, 0), 'nato', 'army')
        second_platoon = p.paste((*destination_path, 0), 'nato', 'army')
        self.assertEqual((display_name(first_platoon), display_name(second_platoon)),
                         ('A Platoon', 'B Platoon'))
        self.assertNotEqual(first_platoon['id'], second_platoon['id'])

        set_name(p.node((0,))['definition'], '3rd Battalion')
        p.copy((0,))
        first_battalion = p.paste((), 'nato', 'army')
        second_battalion = p.paste((), 'nato', 'army')
        self.assertEqual((display_name(first_battalion['definition']),
                          display_name(second_battalion['definition'])),
                         ('1st Battalion', '2nd Battalion'))
        self.assertNotEqual(first_battalion['id'], second_battalion['id'])
        p.validate()
        p.save()
        reopened = PawnProject(self.campaign, self.catalog)
        self.assertEqual([display_name(row['definition']) for row in reopened.battalions[-2:]],
                         ['1st Battalion', '2nd Battalion'])

    def test_battalion_ordinals_are_scoped_to_coalition_and_view(self):
        p = self.project
        set_name(p.node((0,))['definition'], '1st Squadron')
        set_name(p.node((2,))['definition'], '1st Squadron')
        set_name(p.node((3,))['definition'], '3rd Squadron')
        p.copy((3,))
        pasted = p.paste((), 'nato', 'air')
        self.assertEqual(display_name(pasted['definition']), '1st Squadron')

    def test_editor_apply_saves_artillery_and_air_defence_support_without_display(self):
        self.project.node((0,))['definition']['initial_state'] = {'fatigue': 2, 'action_points': 9}
        for index, kind, role, radius, points in ((0, 'artillery', 'ground_support', '10', 'Auto (5)'),
                                                   (1, 'air_defence', 'auxiliary_support', '6', '8')):
            app = PawnEditor.__new__(PawnEditor)
            app.project, app.path, app.form_dirty = self.project, (index,), True
            values = {
                'name': self.project.node((index,))['definition']['name'],
                'organization': 'Brigade', 'country': 'US', 'emblem': '',
                'type': 'mechanized', 'battle_role': role, 'icon': '', 'aircraft_role': '',
                'support_kind': kind, 'support_radius_ap': radius, 'action_points': points, 'visual': '',
            }
            app.fields = {key: Mock(get=Mock(return_value=value)) for key, value in values.items()}
            app.visual_choices = {}
            app.tree, app.load_form, app.status, app.error = Mock(), Mock(), Mock(), Mock()
            self.assertTrue(app.apply())
            app.error.assert_not_called()
        deployments = self.project.documents['deployments.yaml']['deployments']
        deployments[0]['action_points'] = 9
        self.project.copy((0,))
        copied = self.project.paste((), 'nato', 'army')
        self.project.save()
        reopened = PawnProject(self.campaign, self.catalog)
        for index, kind, radius in ((0, 'artillery', 10), (1, 'air_defence', 6)):
            self.assertEqual(reopened.node((index,))['definition']['strategic']['support'],
                             {'kind': kind, 'radius_ap': radius})
        self.assertEqual(reopened.node((0,))['definition']['initial_state'], {'fatigue': 2})
        self.assertEqual(reopened.node((1,))['definition']['initial_state'], {'action_points': 8})
        points_by_pawn = {row['battalion']: row.get('action_points')
                          for row in reopened.documents['deployments.yaml']['deployments']}
        self.assertEqual(points_by_pawn['blue'], 9)
        self.assertEqual(points_by_pawn[copied['id']], 5)

    def test_emblem_tokens_are_optional_and_loaded_without_rewriting_the_recipe(self):
        self.assertEqual(self.project.emblem_tokens, ())
        self.write('emblems.yaml', {'schema': 1, 'emblems': [
            {'token': 'Texture_Division_Emblem_AGF_Test', 'image': 'artwork/test.png'},
            {'token': 'Texture_Division_Emblem_Stock', 'image': 'artwork/stock.png'}]})
        original = (self.campaign / 'emblems.yaml').read_bytes()
        project = PawnProject(self.campaign, self.catalog)
        self.assertEqual(project.emblem_tokens, (
            'Texture_Division_Emblem_AGF_Test', 'Texture_Division_Emblem_Stock'))
        set_name(project.node((0,))['definition'], 'New name')
        project.save()
        self.assertEqual((self.campaign / 'emblems.yaml').read_bytes(), original)

    def test_invalid_emblem_recipes_report_the_source_file(self):
        entry = {'token': 'Texture_Division_Emblem_AGF_Test', 'image': 'artwork/test.png'}
        for document in (
                {'schema': 2, 'emblems': []}, {'schema': 1, 'emblems': {}},
                {'schema': 1, 'emblems': [entry, entry]},
                {'schema': 1, 'emblems': [{'token': '', 'image': 'test.png'}]}):
            with self.subTest(document=document):
                self.write('emblems.yaml', document)
                with self.assertRaisesRegex(ValueError, 'emblems.yaml'):
                    PawnProject(self.campaign, self.catalog)

    def test_battalion_names_become_valid_ascii_snake_case_identifiers(self):
        for name, expected in (
                ('Naval Infantry Bn', 'naval_infantry_bn'),
                ('1st / Tank Battalion', 'bn_1st_tank_battalion'),
                ('Élite-Armour Bn.', 'elite_armour_bn'),
                ('880-й обмп', 'bn_880_y_obmp'),
                ('---', 'battalion')):
            with self.subTest(name=name):
                self.assertEqual(battalion_id(name), expected)

    def test_id_migration_uses_raw_name_and_preserves_positions_orders_and_child_ids(self):
        p = self.project
        row = p.node((0,))
        row['definition']['name'] = 'Naval Infantry Bn'
        original_deployment = copy.deepcopy(p.documents['deployments.yaml']['deployments'][0])
        original_order = copy.deepcopy(p.documents['ai.yaml']['orders'][0])
        p.save()
        self.assertEqual(row['id'], 'naval_infantry_bn')
        self.assertEqual(row['definition']['name_text']['en'], 'blue')
        self.assertEqual(row['definition']['companies'][0]['id'], 'c1')
        self.assertEqual(row['definition']['companies'][0]['platoons'][0]['id'], 'p1')
        self.assertEqual(p.documents['deployments.yaml']['deployments'][0], {
            **original_deployment, 'id': 'dep_naval_infantry_bn', 'battalion': 'naval_infantry_bn'})
        self.assertEqual(p.documents['ai.yaml']['orders'][0], {**original_order, 'unit': 'dep_naval_infantry_bn'})
        self.assertIsNone(p.save())
        self.assertIsNone(PawnProject(self.campaign, self.catalog).save())

    def test_swapped_names_update_references_simultaneously_without_changing_ai_targets(self):
        p = self.project
        p.node((0,))['definition']['name'] = 'blue_two'
        p.node((1,))['definition']['name'] = 'blue'
        order = p.documents['ai.yaml']['orders'][0]
        order.update(target='blue', route=['blue'])
        p.save()
        entries = p.documents['deployments.yaml']['deployments']
        self.assertEqual((entries[0]['id'], entries[0]['battalion'], entries[0]['position']),
                         ('dep_blue_two', 'blue_two', [4, 5]))
        self.assertEqual((entries[1]['id'], entries[1]['battalion'], entries[1]['position']),
                         ('dep_blue', 'blue', [6, 7]))
        self.assertEqual(order['unit'], 'dep_blue_two')
        self.assertEqual(order['target'], 'blue')
        self.assertEqual(order['route'], ['blue'])
        self.assertIsNone(p.save())

    def test_duplicate_names_reserve_natural_suffix_names_and_stay_stable_after_reordering(self):
        p = self.project
        for index, name in enumerate(('Echo', 'Echo', 'Echo 2')):
            p.node((index,))['definition']['name'] = name
        rows = p.battalions[:3]
        p.save()
        self.assertEqual([row['id'] for row in rows], ['echo', 'echo_3', 'echo_2'])
        p.documents['battalions/forces.yaml']['battalions'].reverse()
        p.save()
        self.assertEqual([row['id'] for row in rows], ['echo', 'echo_3', 'echo_2'])
        self.assertIsNone(p.save())

    def test_all_force_files_share_the_same_id_namespace(self):
        p = self.project
        row = p.documents['battalions/forces.yaml']['battalions'].pop(1)
        row['definition']['name'] = 'blue'
        self.write('battalions/forces.yaml', p.documents['battalions/forces.yaml'])
        self.write('battalions/extra.yaml', {'schema': 1, 'battalions': [row]})
        p = PawnProject(self.campaign, self.catalog)
        p.save()
        self.assertEqual([r['id'] for r in p.battalions if r['definition']['name'] == 'blue'], ['blue_2', 'blue'])
        deployment = next(r for r in p.documents['deployments.yaml']['deployments'] if r['position'] == [6, 7])
        self.assertEqual(deployment['battalion'], 'blue_2')
        self.assertEqual(deployment['id'], 'dep_blue_2')

    def test_air_wing_reinforcement_event_and_production_references_are_updated(self):
        p = self.project
        p.node((0,))['definition']['name'] = 'Naval Infantry'
        p.node((3,))['definition']['name'] = 'Fighter Wing'
        self.write('battalions/forces.yaml', p.documents['battalions/forces.yaml'])
        self.write('reinforcements.yaml', {'schema': 1, 'reinforcements': [
            {'id': 'arrival', 'battalion': 'blue', 'position': [10, 20]}]})
        self.write('production.yaml', {'schema': 1, 'groups': [
            {'id': 'reserves', 'battalions': ['blue', 'blue_two'],
             'member_ai': {'blue': {'type': 'defend', 'target': 'blue'}}}]})
        events = p.documents['events.yaml']
        events['events'][0].update(title={'en': 'blue', 'ru': 'NA'}, effects=[
            {'spawn': 'blue'}, {'action_points': 2, 'battalion': 'blue'},
            {'spawn': {'battalion': 'blue'}}])
        events['events'][0]['choices'][0]['effects'] = [{'casualties': 1, 'battalion': 'blue'}]
        self.write('events.yaml', events)
        p = PawnProject(self.campaign, self.catalog)
        p.save()
        self.assertEqual(p.aviation['wings'][0]['battalion'], 'fighter_wing')
        self.assertEqual(p.documents['reinforcements.yaml']['reinforcements'][0]['battalion'], 'naval_infantry')
        group = p.documents['production.yaml']['groups'][0]
        self.assertEqual(group['battalions'], ['naval_infantry', 'blue_two'])
        self.assertEqual(group['member_ai'], {'naval_infantry': {'type': 'defend', 'target': 'blue'}})
        event = p.documents['events.yaml']['events'][0]
        self.assertEqual(event['effects'], [
            {'spawn': 'naval_infantry'}, {'action_points': 2, 'battalion': 'naval_infantry'},
            {'spawn': {'battalion': 'naval_infantry'}}])
        self.assertEqual(event['choices'][0]['effects'][0]['battalion'], 'naval_infantry')
        self.assertEqual(event['title']['en'], 'blue')
        self.assertIsNone(p.save())

    def test_failed_id_migration_restores_all_files_and_retry_keeps_references_consistent(self):
        p = self.project
        set_name(p.node((0,))['definition'], 'Naval Infantry')
        originals = {name: (self.campaign / name).read_bytes() for name in p.documents}
        real_replace = os.replace
        calls = []
        def fail_third(source, destination):
            calls.append(destination)
            if len(calls) == 3:
                raise OSError('simulated replacement failure')
            real_replace(source, destination)
        with patch('warno_ag.terrain_campaign.os.replace', side_effect=fail_third):
            with self.assertRaises(OSError):
                p.save()
        for name, raw in originals.items():
            self.assertEqual((self.campaign / name).read_bytes(), raw)
        p.save()
        reopened = PawnProject(self.campaign, self.catalog)
        self.assertEqual(reopened.node((0,))['id'], 'naval_infantry')
        self.assertEqual(reopened.documents['deployments.yaml']['deployments'][0]['battalion'], 'naval_infantry')
        self.assertEqual(reopened.documents['ai.yaml']['orders'][0]['unit'], 'dep_naval_infantry')
        self.assertIsNone(reopened.save())

    def test_catalog_filters_names_category_and_coalition(self):
        self.assertEqual([r['id'] for r in self.catalog.search('nato', category='vehicle', text='abr')], ['Tank_US'])
        self.assertEqual({r['id'] for r in self.catalog.search('pact')}, {'Tank_SOV', 'Jet_SOV'})
        self.assertNotIn('Mystery_XX', [r['id'] for r in self.catalog.search('nato')])
        self.assertIn('Truck_US', self.catalog.transports)
        self.assertNotIn('Howitzer_US', self.catalog.transports)

    def test_nation_suffix_filter_with_multiple_nations_empty_and_coalition(self):
        catalog = self.extend_nation_catalog()
        self.assertEqual(catalog.nations('nato'), ['NL', 'US'])
        self.assertEqual(catalog.nations('pact'), ['DDR', 'SOV'])
        self.assertEqual({r['id'] for r in catalog.search('nato', nations={'NL'})},
                         {'Rifles_Dragon_NL', 'Truck_NL', 'A6E_Intruder_NL'})
        self.assertEqual(catalog.search('nato', nations=set()), [])
        self.assertEqual(catalog.search('nato', nations={'SOV', 'XX'}), [])
        self.assertEqual(catalog.search('nato', nations={'NL', 'US'}), catalog.search('nato'))
        self.assertEqual([r['id'] for r in catalog.search('nato', nations={'NL'}, category='infantry', text='dragon')],
                         ['Rifles_Dragon_NL'])

    def test_used_units_cover_live_army_and_air_rosters_but_not_unused_packs(self):
        p = self.project
        p.documents['packs.yaml']['packs'].append({
            'id': 'unused_pack', 'unit': 'Rifle_US', 'transport': 'Truck_US', 'experience': 2, 'number': 1})
        self.assertEqual(p.used_units, {'Tank_US', 'Tank_SOV', 'Jet_US', 'Jet_SOV'})
        p.set_unit((1, 0, 0), 'Rifle_US', 'Truck_US', experience=2, index=0)
        self.assertEqual(p.used_units, {'Tank_US', 'Tank_SOV', 'Jet_US', 'Jet_SOV', 'Rifle_US', 'Truck_US'})
        p.remove((1,))
        self.assertEqual(p.used_units, {'Tank_US', 'Tank_SOV', 'Jet_US', 'Jet_SOV'})

    def test_cross_battalion_company_and_platoon_copies_are_independent(self):
        p = self.project
        p.copy((0, 0))
        pasted = p.paste((1,), 'nato', 'army')
        self.assertEqual(pasted['id'], 'c1_2')
        pasted['platoons'][0]['units'][0]['count'] = 9
        self.assertEqual(p.node((0, 0, 0))['units'][0]['count'], 3)
        p.copy((0, 0, 0))
        pasted = p.paste((1, 0), 'nato', 'army')
        self.assertEqual(pasted['id'], 'p1_2')
        self.assertEqual(len(p.node((1, 0))['platoons']), 2)
        with self.assertRaises(ValueError):
            p.paste((2, 0), 'pact', 'army')

    def test_batch_copy_pastes_each_company_into_each_parent(self):
        p = self.project
        p.add((0,), 'nato', 'army', 'Second company')
        p.copy_many(((0, 0), (0, 1)))
        added = p.paste_many(((0,), (1,)), 'nato', 'army')
        self.assertEqual(len(added), 4)
        self.assertEqual([len(p.node((index,))['definition']['companies']) for index in (0, 1)], [4, 3])
        self.assertEqual(len({row['id'] for parent, row in added if parent == (0,)}), 2)
        added[0][1]['platoons'][0]['units'][0]['count'] = 9
        self.assertEqual(p.node((0, 0, 0))['units'][0]['count'], 3)
        self.assertEqual(added[2][1]['platoons'][0]['units'][0]['count'], 3)
        p.copy_many(((0,), (1,)))
        battalions = p.paste_many(((),), 'nato', 'army')
        self.assertEqual(len(battalions), 2)
        self.assertEqual(len({row['id'] for _, row in battalions}), 2)
        p.save()
        self.assertEqual(len(PawnProject(self.campaign, self.catalog).battalions), 7)

    def test_batch_unit_updates_preserve_other_fields_and_rollback_on_failure(self):
        catalog = self.extend_nation_catalog()
        p = PawnProject(self.campaign, catalog)
        path = (0, 0, 0)
        other_path = (1, 0, 0)
        p.add_units((path, other_path), 'Rifle_US', 'Truck_US', experience=1, count=5)
        self.assertEqual(len(p.node(other_path)['units']), 2)
        p.update_units(path, (0, 1), 'count', 7)
        p.update_units(path, (0, 1), 'experience', 2)
        entries = p.node(path)['units']
        self.assertEqual([entry['count'] for entry in entries], [7, 7])
        self.assertEqual([p.packs[entry['type']]['experience'] for entry in entries], [2, 2])
        self.assertEqual([p.packs[entry['type']]['unit'] for entry in entries], ['Tank_US', 'Rifle_US'])
        self.assertEqual(p.packs[entries[1]['type']]['transport'], 'Truck_US')
        before = copy.deepcopy(p.documents)
        with self.assertRaisesRegex(ValueError, 'does not use a transport'):
            p.update_units(path, (1, 0), 'transport', 'Truck_NL')
        self.assertEqual(p.documents, before)
        p.update_units(path, (1,), 'transport', 'Truck_NL')
        self.assertEqual(p.packs[p.node(path)['units'][1]['type']]['transport'], 'Truck_NL')
        before = copy.deepcopy(p.documents)
        with self.assertRaisesRegex(ValueError, 'requires a transport'):
            p.update_units(path, (1, 0), 'type', 'Rifle_US')
        self.assertEqual(p.documents, before)
        p.update_units(path, (0, 1), 'type', 'Tank_US')
        self.assertEqual([p.packs[entry['type']]['unit'] for entry in p.node(path)['units']],
                         ['Tank_US', 'Tank_US'])
        self.assertEqual([p.packs[entry['type']]['experience'] for entry in p.node(path)['units']], [2, 2])
        self.assertEqual([entry['count'] for entry in p.node(path)['units']], [7, 7])
        self.assertEqual([p.packs[entry['type']]['transport'] for entry in p.node(path)['units']], [None, None])
        p.update_units(path, (0, 1), 'all', {'unit': 'Tank_US', 'transport': None,
                                           'experience': 3, 'count': 4})
        self.assertEqual([entry['count'] for entry in p.node(path)['units']], [4, 4])
        self.assertEqual([p.packs[entry['type']]['transport'] for entry in p.node(path)['units']], [None, None])
        p.save()
        PawnProject(self.campaign, catalog).validate(complete=True)

    def test_copy_wing_duplicates_assignment_with_new_battalion_id(self):
        p = self.project
        p.copy((3,))
        row = p.paste((), 'nato', 'air')
        self.assertEqual(row['id'], 'blue_air_2')
        self.assertEqual(p.wing(row)['airfield'], 'blue_base')
        p.wing(row)['available']['turn'] = 4
        self.assertEqual(p.wing(p.node((3,)))['available']['turn'], 1)
        p.validate(complete=True)

    def test_add_rename_and_remove_hierarchy(self):
        p = self.project
        row = p.add((), 'pact', 'army', 'New pawn')
        path = (p.battalions.index(row),)
        company = p.add(path, 'pact', 'army', 'New company')
        p.add((*path, 0), 'pact', 'army', 'New platoon')
        set_name(company, 'Renamed company')
        self.assertEqual(company['name_text'], {'en': 'Renamed company', 'ru': 'NA'})
        p.remove((*path, 0, 0))
        p.remove((*path, 0))
        p.remove(path)
        self.assertEqual(len(p.battalions), 5)
        before = copy.deepcopy(p.documents)
        with self.assertRaises(ValueError):
            p.add((), 'nato', 'army', 'x' * 31)
        self.assertEqual(p.documents, before)

    def test_unit_edit_creates_pack_without_mutating_shared_pack(self):
        p = self.project
        p.set_unit((0, 0, 0), 'Rifle_US', 'Truck_US', experience=2, number=2, count=5, index=0)
        entry = p.node((0, 0, 0))['units'][0]
        self.assertEqual(p.packs[entry['type']]['unit'], 'Rifle_US')
        self.assertEqual(p.packs[entry['type']]['number'], 2)
        self.assertEqual(p.node((1, 0, 0))['units'][0], {'type': 'tank_us', 'count': 3})
        p.set_unit((1, 0, 0), 'Rifle_US', 'Truck_US', experience=2, number=2, count=1)
        self.assertEqual(len(p.documents['packs.yaml']['packs']), 1)
        for options in ({'unit': 'Tank_SOV'}, {'unit': 'Rifle_US', 'transport': 'Tank_US'},
                        {'unit': 'Rifle_US', 'transport': 'Howitzer_US'},
                        {'unit': 'Tank_US', 'experience': 4}, {'unit': 'Tank_US', 'count': 0}):
            before = copy.deepcopy(p.documents)
            with self.assertRaises(ValueError):
                p.set_unit((0, 0, 0), **options)
            self.assertEqual(p.documents, before)

    def test_infantry_and_transportable_vehicles_require_transport_without_partial_edits(self):
        p = self.project
        for unit in ('Rifle_US', 'Howitzer_US'):
            for index in (None, 0):
                with self.subTest(unit=unit, index=index):
                    before = copy.deepcopy(p.documents)
                    with self.assertRaisesRegex(ValueError, 'requires a transport'):
                        p.set_unit((0, 0, 0), unit, index=index)
                    self.assertEqual(p.documents, before)
            p.set_unit((0, 0, 0), unit, 'Truck_US')
            entry = p.node((0, 0, 0))['units'][-1]
            self.assertEqual(p.packs[entry['type']]['transport'], 'Truck_US')

    def test_vehicle_weapon_teams_require_and_keep_their_transport(self):
        self.catalog = self.extend_weapon_team_catalog()
        self.project.catalog = self.catalog
        for path, unit, transport in (((0, 0, 0), 'HMGteam_M60_US', 'Truck_US'),
                                      ((2, 0, 0), 'HMGteam_AGS17_SOV', 'Truck_SOV')):
            with self.subTest(unit=unit):
                self.assertTrue(self.catalog.requires_transport(unit))
                before = copy.deepcopy(self.project.documents)
                with self.assertRaisesRegex(ValueError, 'requires a transport'):
                    self.project.set_unit(path, unit)
                self.assertEqual(self.project.documents, before)
                self.project.set_unit(path, unit, transport)
                entry = self.project.node(path)['units'][-1]
                self.assertEqual(self.project.packs[entry['type']]['transport'], transport)

    def test_other_units_ignore_even_stale_or_enemy_transport_selections(self):
        p = self.project
        for path, unit in (((0, 0, 0), 'Tank_US'), ((3, 0, 0), 'Jet_US')):
            for transport in ('Truck_US', 'Tank_SOV', 'missing_transport'):
                with self.subTest(unit=unit, transport=transport):
                    p.set_unit(path, unit, transport, index=0)
                    entry = p.node(path)['units'][0]
                    self.assertIsNone(p.packs[entry['type']]['transport'])
        self.assertEqual(p.documents['packs.yaml']['packs'], [])

    def test_transportable_tag_only_requires_transport_for_vehicle_category(self):
        self.catalog.units['Howitzer_US']['category'] = 'helicopter'
        self.project.set_unit((0, 0, 0), 'Howitzer_US', 'Truck_US')
        entry = self.project.node((0, 0, 0))['units'][-1]
        self.assertIsNone(self.project.packs[entry['type']]['transport'])

    def test_stock_fob_omitted_from_csv_survives(self):
        self.project.node((0, 0, 0))['units'].append({'type': 'fob_us', 'count': 1})
        self.project.update_units((0, 0, 0), (1,), 'count', 4)
        self.assertEqual(self.project.node((0, 0, 0))['units'][1], {'type': 'fob_us', 'count': 4})
        self.project.validate(complete=True)
        self.project.save()

    def test_campaign_only_transport_remains_available(self):
        self.project.documents['packs.yaml']['packs'].append({
            'id': 'campaign_transport', 'unit': 'Rifle_US', 'transport': 'Tank_US',
            'experience': 1, 'number': 1})
        self.assertIn('Tank_US', self.project.transports)
        self.project.set_unit((0, 0, 0), 'Rifle_US', transport='Tank_US', experience=2)
        self.assertEqual(self.project.packs[self.project.node((0, 0, 0))['units'][-1]['type']]['transport'], 'Tank_US')

    def test_delete_removes_arrivals_ai_and_wing_without_touching_other_orders(self):
        self.project.remove((0,))
        self.assertEqual([row['battalion'] for row in self.project.documents['deployments.yaml']['deployments']],
                         ['blue_two', 'red'])
        self.assertEqual(self.project.documents['ai.yaml']['orders'], [{'unit': 'other', 'type': 'hold'}])
        air_index = next(i for i, r in enumerate(self.project.battalions) if r['id'] == 'blue_air')
        self.project.remove((air_index,))
        self.assertEqual([w['battalion'] for w in self.project.aviation['wings']], ['red_air'])

    def test_delete_blocks_production_and_event_references(self):
        for document in ({'groups': [{'battalions': ['blue']}]},
                         {'groups': [{'member_ai': {'blue': {}}}]},
                         {'events': [{'effects': [{'spawn': 'blue'}]}]},
                         {'events': [{'effects': [{'spawn': {'battalion': 'blue'}}]}]}):
            self.project.documents['production.yaml'] = document
            with self.assertRaisesRegex(ValueError, 'references first'):
                self.project.remove((0,))
            self.assertEqual(self.project.node((0,))['id'], 'blue')

    def test_numbered_backups_original_bytes_localization_and_only_changed_files(self):
        p = self.project
        force_path = self.campaign / 'battalions/forces.yaml'
        original = force_path.read_bytes()
        deployment = (self.campaign / 'deployments.yaml').read_bytes()
        set_name(p.node((0,))['definition'], 'Renamed pawn')
        self.assertEqual(p.save(), self.campaign / 'backups/backup-01')
        self.assertEqual((self.campaign / 'backups/backup-01/battalions/forces.yaml').read_bytes(), original)
        self.assertEqual((self.campaign / 'backups/backup-01/deployments.yaml').read_bytes(), deployment)
        deployment_row = yaml.safe_load((self.campaign / 'deployments.yaml').read_text())['deployments'][0]
        self.assertEqual(deployment_row['battalion'], 'renamed_pawn')
        self.assertEqual(deployment_row['id'], 'dep_renamed_pawn')
        self.assertEqual(deployment_row['position'], [4, 5])
        self.assertEqual(p.documents['ai.yaml']['orders'][0]['unit'], 'dep_renamed_pawn')
        self.assertIsNone(p.save())
        translations = yaml.safe_load((self.campaign / 'localization.yaml').read_text())['translations']
        self.assertEqual(translations['fr']['Brigade'], 'Existing')
        self.assertEqual(translations['fr']['Renamed pawn'], 'NA')
        self.assertEqual(translations['de']['Renamed pawn'], 'NA')
        p.node((0, 0, 0))['units'][0]['count'] = 7
        self.assertEqual(p.save(), self.campaign / 'backups/backup-02')
        reopened = PawnProject(self.campaign, self.catalog)
        self.assertEqual(display_name(reopened.node((0,))['definition']), 'Renamed pawn')
        self.assertEqual(reopened.node((0, 0, 0))['units'][0]['count'], 7)
        self.assertFalse(reopened.dirty)

    def test_save_reconciles_all_existing_army_battalions_without_other_edits(self):
        filename = 'deployments.yaml'
        document = self.project.documents[filename]
        document['deployments'] = document['deployments'][:1]
        self.write(filename, document)
        force_document = self.project.documents['battalions/forces.yaml']
        moved = force_document['battalions'].pop(1)
        self.write('battalions/forces.yaml', force_document)
        self.write('battalions/extra.yaml', {'schema': 1, 'battalions': [moved]})
        original = (self.campaign / filename).read_bytes()
        forces = (self.campaign / 'battalions/forces.yaml').read_bytes()
        p = PawnProject(self.campaign, self.catalog)
        self.assertFalse(p.dirty)
        backup = p.save()
        entries = yaml.safe_load((self.campaign / filename).read_text())['deployments']
        self.assertEqual(entries[0], document['deployments'][0])
        self.assertEqual({row['battalion'] for row in entries}, {'blue', 'blue_two', 'red'})
        for row in entries[1:]:
            self.assertEqual(row['position'], [-1, -1])
            self.assertEqual(row['side'], 'pact' if row['battalion'] == 'red' else 'nato')
            self.assertEqual((row['fatigue'], row['action_points'], row['frozen_turns']), (0, 12, 0))
        self.assertEqual((backup / filename).read_bytes(), original)
        self.assertEqual((self.campaign / 'battalions/forces.yaml').read_bytes(), forces)
        self.assertIsNone(p.save())
        reopened = PawnProject(self.campaign, self.catalog)
        self.assertIsNone(reopened.save())

    def test_new_copied_and_helicopter_battalions_get_unique_deployments(self):
        p = self.project
        added = p.add((), 'pact', 'army', 'New battalion')
        added['definition']['strategic']['type'] = 'helicopter'
        added['definition']['initial_state'] = {'fatigue': 3, 'action_points': 5}
        p.copy((0,))
        copied = p.paste((), 'nato', 'army')
        existing = p.documents['deployments.yaml']['deployments']
        existing[2]['id'] = 'dep_' + copied['id']
        p.save()
        entries = {row['battalion']: row for row in existing}
        self.assertEqual(entries[copied['id']]['id'], 'dep_' + copied['id'])
        self.assertEqual(entries['red']['id'], 'dep_red')
        self.assertEqual(entries[copied['id']]['position'], [-1, -1])
        self.assertEqual(entries[added['id']]['position'], [-1, -1])
        self.assertEqual(entries[added['id']]['fatigue'], 3)
        self.assertEqual(entries[added['id']]['action_points'], 5)
        self.assertNotIn('blue_air', entries)
        self.assertNotIn('red_air', entries)

    def test_save_creates_missing_deployment_document(self):
        (self.campaign / 'deployments.yaml').unlink()
        p = PawnProject(self.campaign, self.catalog)
        backup = p.save()
        document = yaml.safe_load((self.campaign / 'deployments.yaml').read_text())
        self.assertEqual(document['schema'], 1)
        self.assertEqual(len(document['deployments']), 3)
        manifest = json.loads((backup / 'manifest.json').read_text())
        self.assertIn('deployments.yaml', manifest['created'])

    def test_new_deployment_appears_as_invalid_and_can_be_placed_in_terrain_editor(self):
        from warno_ag.terrain_project import TerrainProject
        from warno_ag.terrain_units import CampaignUnits
        p = self.project
        p.copy((0,))
        copied = p.paste((), 'nato', 'army')
        p.save()
        units = CampaignUnits(self.campaign)
        key = next(key for key, row in units.units.items() if row.get('battalion') == copied['id'])
        terrain = TerrainProject(self.campaign, {'bounds': [0, 0, 100, 100]}, {
            'schema': 1, 'strategic_grid': {'bounds': [0, 0, 100, 100],
                'dimensions': {'width': 2, 'height': 2}, 'default_terrain': 'StrategicPlain'}})
        self.assertEqual(units.placements(terrain)[key]['reasons'], ['Out of bounds'])
        units.move(key, (1, 1), terrain)
        self.assertEqual(units.placements(terrain)[key]['reasons'], [])

    def test_failed_deployment_save_rolls_back_and_retry_does_not_duplicate(self):
        p = self.project
        p.copy((0,))
        copied = p.paste((), 'nato', 'army')
        originals = {name: (self.campaign / name).read_bytes() for name in p.documents}
        real_replace = os.replace
        calls = []
        def fail_second(source, destination):
            calls.append(destination)
            if len(calls) == 2:
                raise OSError('simulated replacement failure')
            real_replace(source, destination)
        with patch('warno_ag.terrain_campaign.os.replace', side_effect=fail_second):
            with self.assertRaises(OSError):
                p.save()
        for name, raw in originals.items():
            self.assertEqual((self.campaign / name).read_bytes(), raw)
        p.save()
        entries = p.documents['deployments.yaml']['deployments']
        self.assertEqual(sum(row['battalion'] == copied['id'] for row in entries), 1)

    def test_external_change_and_new_force_file_prevent_save(self):
        self.project.node((0, 0, 0))['units'][0]['count'] = 8
        force_path = self.campaign / 'battalions/forces.yaml'
        original = force_path.read_bytes()
        with (self.campaign / 'aviation.yaml').open('a') as stream:
            stream.write('\n# external edit\n')
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.project.save()
        self.assertEqual(force_path.read_bytes(), original)
        self.project = PawnProject(self.campaign, self.catalog)
        self.project.node((0, 0, 0))['units'][0]['count'] = 9
        self.write('battalions/extra.yaml', {'schema': 1, 'battalions': []})
        with self.assertRaisesRegex(ValueError, 'file list changed'):
            self.project.save()

    def test_failed_save_rolls_back_the_whole_set(self):
        p = self.project
        p.node((0, 0, 0))['units'][0]['count'] = 8
        set_name(p.node((0,))['definition'], 'Renamed')
        originals = {name: (self.campaign / name).read_bytes() for name in p.documents}
        real_replace = os.replace
        calls = []
        def fail_second(source, destination):
            calls.append(destination)
            if len(calls) == 2:
                raise OSError('simulated replacement failure')
            real_replace(source, destination)
        with patch('warno_ag.terrain_campaign.os.replace', side_effect=fail_second):
            with self.assertRaises(OSError):
                p.save()
        for name, raw in originals.items():
            self.assertEqual((self.campaign / name).read_bytes(), raw)
        self.assertTrue(p.dirty)

    def test_multiple_force_files_keep_their_ownership(self):
        extra = self.project.node((1,))
        self.project.documents['battalions/forces.yaml']['battalions'].remove(extra)
        self.write('battalions/extra.yaml', {'schema': 1, 'battalions': [extra]})
        self.write('battalions/forces.yaml', self.project.documents['battalions/forces.yaml'])
        p = PawnProject(self.campaign, self.catalog)
        index = next(i for i, row in enumerate(p.battalions) if row['id'] == 'blue_two')
        set_name(p.node((index,))['definition'], 'Extra file pawn')
        p.save()
        self.assertEqual(yaml.safe_load((self.campaign / 'battalions/extra.yaml').read_text())['battalions'][0]['definition']['name'], 'Extra file pawn')

    def test_incomplete_drafts_save_but_check_requires_full_roster(self):
        self.project.add((), 'nato', 'army', 'Draft')
        self.project.save()
        with self.assertRaisesRegex(ValueError, 'company'):
            self.project.validate(complete=True)

    def test_wing_availability_validation(self):
        wing = self.project.wing(self.project.node((3,)))
        wing['available'] = {'event': 'blue_choice', 'choice': 1}
        wing['withdraw_turn'] = 5
        self.project.validate(complete=True)
        wing['available']['event'] = 'red_choice'
        with self.assertRaisesRegex(ValueError, 'friendly event'):
            self.project.validate()
        wing['available'] = {'turn': 6}
        with self.assertRaisesRegex(ValueError, 'dated arrival'):
            self.project.validate()


class PawnEditorDesktopTests(PawnFixture):
    def setUp(self):
        super().setUp()
        import tkinter as tk
        from warno_ag.pawn_editor import PawnEditor
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.app = PawnEditor(self.root)
        self.app.campaign_path.set(str(self.campaign))
        self.app.catalog_path.set(str(self.catalog_folder))
        self.app.open()
        self.root.update()

    def select(self, path):
        self.app.tree.selection_set(self.app.iid(path))
        self.app.select_node()
        self.root.update()

    def drag(self, widget, source, target, after=False):
        press = Mock(x=30, y=30, state=0)
        drop = Mock(x=40, y=65 if after else 55, state=0)
        with patch.object(widget, 'identify_row', return_value=source), \
                patch.object(widget, 'identify_element', return_value='Treeitem.text'):
            if widget is self.app.tree:
                self.app._tree_click(press)
            else:
                self.app._drag_press(press, widget)
        with patch.object(widget, 'identify_row', return_value=target), \
                patch.object(widget, 'bbox', return_value=(0, 50, 100, 20)):
            self.app._drag_motion(drop, widget)
            self.app._drag_release(drop, widget)
        self.root.update()

    def test_drag_formation_and_roster_rows_changes_order_without_new_controls(self):
        self.drag(self.app.tree, '1', '0')
        self.assertEqual(self.app.project.node((0,))['id'], 'blue_two')
        self.assertEqual(self.app.selected_paths, ((0,),))
        self.app.project.add((0,), 'nato', 'army', 'Second company')
        self.app.refresh((0,))
        self.drag(self.app.tree, '0.1', '0.0')
        self.assertEqual(self.app.project.node((0, 0))['name'], 'Second company')
        self.app.project.add((0, 0), 'nato', 'army', 'First platoon')
        self.app.project.add((0, 0), 'nato', 'army', 'Second platoon')
        self.app.refresh((0, 0))
        self.drag(self.app.tree, '0.0.1', '0.0.0')
        self.assertEqual(self.app.project.node((0, 0, 0))['name'], 'Second platoon')
        self.select((0, 0, 1))
        self.app.project.node((0, 0, 1))['units'].extend((
            {'type': 'tank_us', 'count': 3}, {'type': 'rifle_us', 'count': 2}))
        self.app.load_form()
        self.drag(self.app.roster, '1', '0')
        self.assertEqual([row['type'] for row in self.app.project.node((0, 0, 1))['units']],
                         ['rifle_us', 'tank_us'])
        self.assertEqual(self.app.roster.selection(), ('0',))

    def test_drag_to_another_parent_cancels_without_mutation(self):
        self.app.project.add((0,), 'nato', 'army', 'Second company')
        self.app.refresh((0,))
        before = copy.deepcopy(self.app.project.documents['battalions/forces.yaml'])
        self.drag(self.app.tree, '0.0.0', '0.1')
        self.assertEqual(self.app.project.documents['battalions/forces.yaml'], before)

    def test_drag_preserves_expanded_state_of_moved_and_other_formations(self):
        tree = self.app.tree
        tree.item('0', open=False)
        tree.item('1', open=True)
        self.drag(tree, '1', '0')
        self.assertTrue(tree.item('0', 'open'))
        self.assertFalse(tree.item('1', 'open'))
        self.app.project.add((0,), 'nato', 'army', 'Second company')
        self.app.refresh((0,))
        tree.item('0.0', open=True)
        tree.item('0.1', open=False)
        self.drag(tree, '0.1', '0.0')
        self.assertFalse(tree.item('0.0', 'open'))
        self.assertTrue(tree.item('0.1', 'open'))
        self.assertFalse(tree.item('1', 'open'))

    def test_collapse_all_leaves_only_battalions_visible_and_stays_collapsed_after_drag(self):
        tree = self.app.tree
        tree.item('0.0', open=True)
        tree.item('1.0', open=True)
        self.app.collapse_button.invoke()
        for iid in ('0', '0.0', '1', '1.0'):
            self.assertFalse(tree.item(iid, 'open'))
        self.assertEqual(tree.get_children(''), ('0', '1'))
        self.drag(tree, '1', '0')
        for iid in ('0', '0.0', '1', '1.0'):
            self.assertFalse(tree.item(iid, 'open'))


    def test_shift_and_ctrl_click_keep_hierarchy_selection_at_one_level(self):
        self.app.tree.item('0.0', open=True)

        def click(iid, state=0):
            with patch.object(self.app.tree, 'identify_row', return_value=iid), \
                    patch.object(self.app.tree, 'identify_element', return_value='Treeitem.text'):
                self.app._tree_click(Mock(x=30, y=30, state=state))
            self.root.update()

        click('0')
        click('1', 0x1)
        self.assertEqual(self.app.selected_paths, ((0,), (1,)))
        self.assertEqual(self.app.hierarchy_buttons['Remove'].cget('text'), 'Remove [2]')
        click('0', 0x4)
        self.assertEqual(self.app.selected_paths, ((1,),))
        click('0.0', 0x4)
        self.assertEqual(self.app.selected_paths, ((0, 0),))

    def test_bulk_add_copy_and_paste_use_each_selected_parent(self):
        self.app.tree.selection_set(('0', '1'))
        self.app.select_node()
        with patch('warno_ag.pawn_editor.simpledialog.askstring', return_value='New company'):
            self.app.add(1)
        self.assertEqual(len(self.app.project.node((0,))['definition']['companies']), 2)
        self.assertEqual(len(self.app.project.node((1,))['definition']['companies']), 2)
        self.app.tree.selection_set(('0.0', '1.0'))
        self.app.select_node()
        self.app.copy()
        self.app.tree.selection_set(('0', '1'))
        self.app.select_node()
        self.assertEqual(self.app.hierarchy_buttons['Paste'].cget('text'), 'Paste [4]')
        self.app.paste()
        self.assertEqual(len(self.app.project.node((0,))['definition']['companies']), 4)
        self.assertEqual(len(self.app.project.node((1,))['definition']['companies']), 4)

    def test_bulk_add_platoon_and_unit_use_each_selected_parent(self):
        self.app.tree.selection_set(('0.0', '1.0'))
        self.app.select_node()
        with patch('warno_ag.pawn_editor.simpledialog.askstring', return_value='Shared platoon'):
            self.app.add(2)
        self.assertEqual(self.app.selected_paths, ((0, 0, 1), (1, 0, 1)))
        self.assertEqual(self.app.add_unit_button.cget('text'), 'Add unit to platoons [2]')
        self.app.catalog_tree.selection_set('Tank_US')
        self.app.fields['count'].set('2')
        self.app.add_unit()
        self.assertEqual([self.app.project.node(path)['units'][0]['count']
                          for path in ((0, 0, 1), (1, 0, 1))], [2, 2])

    def test_bulk_remove_checks_all_references_before_deleting(self):
        events = self.app.project.documents['events.yaml']['events']
        blocker = {'id': 'block', 'side': 'nato', 'trigger': {'turn': 1}, 'spawn': 'blue_two'}
        events.append(blocker)
        self.app.tree.selection_set(('0', '1'))
        self.app.select_node()
        with patch('warno_ag.pawn_editor.messagebox.showerror') as showerror:
            self.app.remove()
        showerror.assert_called_once()
        self.assertEqual([self.app.project.node((index,))['id'] for index in (0, 1)],
                         ['blue', 'blue_two'])
        events.remove(blocker)
        with patch('warno_ag.pawn_editor.messagebox.askyesno', return_value=True):
            self.app.remove()
        self.assertEqual([row['id'] for row in self.app.project.battalions],
                         ['red', 'blue_air', 'red_air'])

    def test_bulk_roster_field_updates_and_removal(self):
        self.select((0, 0, 0))
        self.app.catalog_tree.selection_set('Rifle_US')
        self.app.fields['transport'].set(self.catalog.label('Truck_US'))
        self.app.add_unit()
        self.app.roster.selection_set(('0', '1'))
        self.app.select_roster()
        self.assertEqual(self.app.fields['count'].get(), '')
        self.app.fields['experience'].set('2')
        self.app.update_units('experience')
        rows = self.app.project.node((0, 0, 0))['units']
        self.assertEqual([row['count'] for row in rows], [3, 1])
        self.assertEqual([self.app.project.packs[row['type']]['experience'] for row in rows], [2, 2])
        self.app.fields['count'].set('6')
        self.app.update_units('count')
        self.assertEqual([row['count'] for row in rows], [6, 6])
        self.app.catalog_tree.selection_set('Tank_US')
        self.app.update_units('type')
        self.assertEqual([self.app.project.packs[row['type']]['transport'] for row in rows], [None, None])
        self.app.remove_unit()
        self.assertEqual(rows, [])

    def test_bulk_transport_update_preserves_unit_xp_and_counts(self):
        self.catalog = self.extend_nation_catalog()
        self.app.open()
        self.select((0, 0, 0))
        self.app.project.add_units(((0, 0, 0),), 'Rifle_US', 'Truck_US', experience=2, count=5)
        self.app.project.add_units(((0, 0, 0),), 'Rifles_Dragon_NL', 'Truck_NL', experience=1, count=7)
        self.app.load_form()
        self.app.roster.selection_set(('1', '2'))
        self.app.select_roster()
        self.app.fields['transport'].set(self.catalog.label('Truck_US'))
        self.app.update_units('transport')
        rows = self.app.project.node((0, 0, 0))['units'][1:]
        self.assertEqual([self.app.project.packs[row['type']]['transport'] for row in rows],
                         ['Truck_US', 'Truck_US'])
        self.assertEqual([self.app.project.packs[row['type']]['unit'] for row in rows],
                         ['Rifle_US', 'Rifles_Dragon_NL'])
        self.assertEqual([self.app.project.packs[row['type']]['experience'] for row in rows], [2, 1])
        self.assertEqual([row['count'] for row in rows], [5, 7])

    def open_with_emblems(self):
        self.write('emblems.yaml', {'schema': 1, 'emblems': [
            {'token': 'Texture_Division_Emblem_AGF_Test', 'image': 'artwork/test.png'},
            {'token': 'Texture_Division_Flight_Night', 'image': 'artwork/flight.png'}]})
        self.app.open()
        self.root.update()

    def test_emblem_dropdown_creates_valid_formation_and_saves_on_selection_change(self):
        self.open_with_emblems()
        self.select((0,))
        self.assertEqual(self.app.emblem_combo['values'], (
            '', 'Texture_Division_Emblem_AGF_Test', 'Texture_Division_Flight_Night'))
        self.assertEqual(str(self.app.emblem_combo['state']), 'readonly')
        self.app.fields['emblem'].set('Texture_Division_Emblem_AGF_Test')
        self.assertTrue(self.app.form_dirty)
        self.select((1,))
        formation = self.app.project.node((0,))['definition']['formation']
        self.assertEqual(formation, {
            'division_id': 'blue', 'regiment_id': 'blue',
            'division_text': {'en': 'Brigade', 'ru': 'NA'},
            'emblem': 'Texture_Division_Emblem_AGF_Test'})
        self.assertTrue(self.app.save())
        from warno_ag.authoring import _load_battalions
        self.assertEqual(_load_battalions(self.campaign)[0]['definition']['formation'], formation)
        self.app.open()
        self.select((0,))
        self.assertEqual(self.app.fields['emblem'].get(), 'Texture_Division_Emblem_AGF_Test')
        self.assertEqual(self.app.project.node((0,))['definition']['formation'], formation)
        self.assertEqual(self.app.project.documents['localization.yaml']['translations']['de']['Brigade'], 'NA')

    def test_support_fields_save_reload_and_clear_for_artillery_and_aa(self):
        for index, kind, role, radius in ((0, 'artillery', 'ground_support', '10'),
                                           (1, 'air_defence', 'auxiliary_support', '6')):
            self.select((index,))
            self.assertEqual(self.app.fields['action_points'].get(), 'Auto (12)')
            self.app.fields['battle_role'].set(role)
            self.app.fields['support_kind'].set(kind)
            self.app.fields['support_radius_ap'].set(radius)
            self.assertEqual(self.app.fields['action_points'].get(),
                             'Auto (5)' if kind == 'artillery' else 'Auto (12)')
            self.assertTrue(self.app.apply())
            self.assertEqual(self.app.project.node((index,))['definition']['strategic']['support'],
                             {'kind': kind, 'radius_ap': int(radius)})
        self.assertTrue(self.app.save())
        self.app.open()
        for index, kind, role, radius in ((0, 'artillery', 'ground_support', '10'),
                                           (1, 'air_defence', 'auxiliary_support', '6')):
            self.select((index,))
            self.assertEqual(self.app.fields['support_kind'].get(), kind)
            self.assertEqual(self.app.fields['support_radius_ap'].get(), radius)
            self.assertEqual(self.app.fields['battle_role'].get(), role)
        self.app.fields['support_kind'].set('')
        self.app.fields['support_radius_ap'].set('')
        self.app.fields['battle_role'].set('fighter')
        self.assertTrue(self.app.apply())
        self.assertNotIn('support', self.app.project.node((1,))['definition']['strategic'])

    def test_invalid_support_edit_leaves_pawn_unchanged(self):
        self.select((0,))
        before = copy.deepcopy(self.app.project.node((0,)))
        self.app.fields['battle_role'].set('ground_support')
        self.app.fields['support_kind'].set('artillery')
        self.app.fields['support_radius_ap'].set('0')
        with patch('warno_ag.pawn_editor.messagebox.showerror'):
            self.assertFalse(self.app.apply())
        self.assertEqual(self.app.project.node((0,)), before)

    def test_emblem_changes_preserve_formation_and_allow_clearing_existing_stock_token(self):
        self.open_with_emblems()
        definition = self.app.project.node((0,))['definition']
        formation = {'division_id': 'shared_division', 'regiment_id': 'regiment',
                     'division_text': {'en': 'Division', 'ru': 'NA'},
                     'emblem': 'Texture_Division_Emblem_US_Stock'}
        definition['formation'] = copy.deepcopy(formation)
        self.select((0,))
        self.assertEqual(self.app.fields['emblem'].get(), formation['emblem'])
        self.assertIn(formation['emblem'], self.app.emblem_combo['values'])
        self.app.fields['name'].set('Renamed')
        self.assertTrue(self.app.apply())
        self.assertEqual(self.app.project.node((0,))['definition']['formation'], formation)
        self.app.fields['emblem'].set('Texture_Division_Emblem_AGF_Test')
        self.assertTrue(self.app.apply())
        self.assertEqual(self.app.project.node((0,))['definition']['formation'],
                         {**formation, 'emblem': 'Texture_Division_Emblem_AGF_Test'})
        self.app.fields['emblem'].set('')
        self.assertTrue(self.app.apply())
        self.assertEqual(self.app.project.node((0,))['definition']['formation'],
                         {k: v for k, v in formation.items() if k != 'emblem'})

    def test_emblems_support_air_battalions_and_are_disabled_for_children(self):
        self.open_with_emblems()
        self.select((0, 0))
        self.assertEqual(str(self.app.emblem_combo['state']), 'disabled')
        self.select((0, 0, 0))
        self.assertEqual(str(self.app.emblem_combo['state']), 'disabled')
        self.app.mode.set('air')
        self.app.change_view()
        self.select((3,))
        wing = copy.deepcopy(self.app.project.wing(self.app.project.node((3,))))
        self.app.fields['emblem'].set('Texture_Division_Emblem_AGF_Test')
        self.assertTrue(self.app.save())
        self.assertEqual(self.app.project.wing(self.app.project.node((3,))), wing)
        self.assertEqual(PawnProject(self.campaign, self.catalog).node((3,))['definition']['formation']['emblem'],
                         'Texture_Division_Emblem_AGF_Test')

    def test_missing_emblem_recipe_and_invalid_selection_preserve_data(self):
        self.select((0,))
        self.assertEqual(self.app.emblem_combo['values'], ('',))
        before = copy.deepcopy(self.app.project.documents)
        self.app.fields['emblem'].set('Texture_Division_Emblem_AGF_Undeclared')
        with patch('warno_ag.pawn_editor.messagebox.showerror'):
            self.assertFalse(self.app.apply())
        self.assertEqual(self.app.project.documents, before)
        self.app.fields['emblem'].set('')
        self.app.fields['name'].set('Renamed')
        self.assertTrue(self.app.apply())
        self.assertNotIn('formation', self.app.project.node((0,))['definition'])

    def test_views_show_only_friendly_pawns_and_units(self):
        self.assertEqual(len(self.app.tree.get_children()), 2)
        self.app.side.set('pact')
        self.app.change_view()
        self.assertEqual(len(self.app.tree.get_children()), 1)
        self.assertEqual(set(self.app.catalog_tree.get_children()), {'Tank_SOV', 'Jet_SOV'})
        self.app.mode.set('air')
        self.app.change_view()
        self.assertEqual(self.app.tree.get_children(), ('4',))

    def test_selection_controls_strategic_and_air_wing_options(self):
        self.select((0,))
        self.assertEqual(self.app.strategic_frame.winfo_manager(), 'grid')
        self.assertNotIn(str(self.app.wing_tab), self.app.notebook.tabs())
        self.select((0, 0))
        self.assertEqual(self.app.strategic_frame.winfo_manager(), '')
        self.app.mode.set('air')
        self.app.change_view()
        self.assertIn(str(self.app.wing_tab), self.app.notebook.tabs())
        self.select((3,))
        self.assertEqual(self.app.strategic_frame.winfo_manager(), 'grid')
        self.assertEqual(self.app.fields['action_points'].get(), '4')
        self.assertTrue(self.app.action_points_combo.instate(('disabled',)))

    def test_battalion_summary_and_automatic_map_model_follow_roster(self):
        self.select((0, 0, 0))
        self.app.project.set_unit((0, 0, 0), 'Rifle_US', 'Truck_US', count=5)
        self.select((0,))
        self.assertEqual(self.app.roster['displaycolumns'], ('count', 'transport_type'))
        rows = [self.app.roster.item(item) for item in self.app.roster.get_children()]
        self.assertEqual([(row['text'], int(row['values'][2]), row['values'][3]) for row in rows], [
            (self.catalog.label('Rifle_US'), 5, self.catalog.label('Truck_US')),
            (self.catalog.label('Tank_US'), 3, '')])
        self.assertEqual(self.app.fields['visual'].get(), self.catalog.label('Rifle_US'))
        self.assertEqual(self.app.project.node((0,))['definition']['strategic']['visual'],
                         {'unit': 'Rifle_US'})
        self.app.fields['visual'].set(self.catalog.label('Tank_US'))
        self.select((0, 0, 0))
        self.assertFalse(self.app.project.node((0,))['definition']['map_model_auto'])
        self.app.project.set_unit((0, 0, 0), 'Rifle_US', 'Truck_US', count=8)
        self.select((0,))
        self.assertEqual(self.app.fields['visual'].get(), self.catalog.label('Tank_US'))
        self.assertTrue(self.app.save())
        self.app.open()
        self.select((0,))
        self.assertEqual(self.app.fields['visual'].get(), self.catalog.label('Tank_US'))

    def test_search_farp_adds_stock_fob_to_each_side(self):
        self.catalog = self.extend_stock_fob_catalog()
        self.app.open()
        self.root.update()
        self.assertIn('logistics', self.app.category_combo['values'])
        for side, path, identifier, pack_id in (
                ('nato', (0, 0, 0), 'FOB_US', 'FOB_US_2'),
                ('pact', (2, 0, 0), 'FOB_SOV', 'FOB_SOV_2')):
            with self.subTest(side=side):
                self.app.side.set(side)
                self.app.change_view()
                self.select(path)
                self.app.search.set('FARP')
                self.assertEqual(self.app.catalog_tree.get_children(), (identifier,))
                self.app.catalog_tree.selection_set(identifier)
                self.app.select_catalog()
                self.assertIn('WARNO stock packs:', self.app.unit_info.get())
                self.assertEqual(self.app.fields['experience'].get(), '2')
                self.app.add_unit()
                self.assertEqual(self.app.project.node(path)['units'][-1]['type'], pack_id)
                self.app.search.set('')
        self.app.mode.set('air')
        self.app.change_view()
        self.app.search.set('FARP')
        self.assertEqual(self.app.catalog_tree.get_children(), ())
        self.assertTrue(self.app.save())
        self.assertEqual(PawnProject(self.campaign, self.catalog).node((2, 0, 0))['units'][-1]['type'],
                         'FOB_SOV_2')

    def test_pending_name_is_applied_when_switching_selection_and_saved(self):
        self.select((0,))
        self.app.fields['name'].set('Blue renamed')
        self.select((1,))
        self.assertEqual(display_name(self.app.project.node((0,))['definition']), 'Blue renamed')
        self.assertTrue(self.app.save())
        self.select((0,))
        self.assertEqual(self.app.project.node((0,))['id'], 'blue_renamed')
        self.assertIn('[blue_renamed]', self.app.selection_label.cget('text'))
        deployment = self.app.project.documents['deployments.yaml']['deployments'][0]
        self.assertEqual(deployment['id'], 'dep_blue_renamed')
        self.assertEqual(deployment['battalion'], 'blue_renamed')
        self.assertEqual(self.app.project.documents['ai.yaml']['orders'][0]['unit'], 'dep_blue_renamed')
        self.assertTrue((self.campaign / 'backups/backup-01').is_dir())

    def test_save_creates_deployment_for_pasted_battalion(self):
        self.select((0,))
        self.app.copy()
        self.app.paste()
        copied = self.app.project.node(self.app.path)
        self.assertTrue(self.app.save())
        entries = yaml.safe_load((self.campaign / 'deployments.yaml').read_text())['deployments']
        entry = next(row for row in entries if row['battalion'] == copied['id'])
        self.assertEqual(entry['position'], [-1, -1])

    def test_bad_name_keeps_selection_and_original_data(self):
        self.select((0,))
        self.app.fields['name'].set('x' * 31)
        with patch('warno_ag.pawn_editor.messagebox.showerror'):
            self.app.tree.selection_set('1')
            self.app.select_node()
            self.root.update()
        self.assertEqual(self.app.path, (0,))
        self.assertEqual(self.app.project.node((0,))['definition']['name'], 'blue')

    def test_cross_battalion_paste_and_catalog_unit_edit(self):
        self.select((0, 0, 0))
        self.app.copy()
        self.select((1, 0))
        self.app.paste()
        self.root.update()
        self.assertEqual(self.app.path, (1, 0, 1))
        self.app.catalog_tree.selection_set('Rifle_US')
        self.app.fields['transport'].set(self.catalog.label('Truck_US'))
        self.app.fields['count'].set('4')
        self.app.add_unit()
        units = self.app.project.node((1, 0, 1))['units']
        self.assertEqual(len(units), 2)
        self.assertEqual(units[1]['count'], 4)
        self.assertEqual(self.app.project.packs[units[1]['type']]['transport'], 'Truck_US')

    def test_catalog_filter_and_roster_edit_preserve_other_platoons(self):
        self.app.category.set('infantry')
        self.assertEqual(self.app.catalog_tree.get_children(), ('Rifle_US',))
        self.app.category.set('')
        self.app.search.set('abr')
        self.assertEqual(self.app.catalog_tree.get_children(), ('Tank_US',))
        self.app.search.set('')
        self.select((0, 0, 0))
        self.app.roster.selection_set('0')
        self.app.select_roster()
        self.app.fields['count'].set('8')
        self.app.fields['name'].set('Renamed platoon')
        self.app.add_unit(update=True)
        self.assertEqual(self.app.project.node((0, 0, 0))['units'][0]['count'], 8)
        self.assertEqual(self.app.project.node((1, 0, 0))['units'][0]['count'], 3)

    def test_transport_search_matches_name_and_id_and_preserves_selection(self):
        label = self.catalog.label('Truck_US')
        self.app.fields['transport'].set(label)
        self.app.transport_search.set('tRuCk')
        self.assertEqual(self.app.transport_combo['values'], ('', label))
        self.app.transport_search.set('truck_US')
        self.assertEqual(self.app.transport_combo['values'], ('', label))
        self.app.transport_search.set('no match')
        self.assertEqual(self.app.transport_combo['values'], ('',))
        self.assertEqual(self.app.fields['transport'].get(), label)
        self.assertFalse(self.app.project.dirty)

    def test_map_model_search_matches_name_and_id_without_changing_selected_model(self):
        self.select((0,))
        selected = self.app.fields['visual'].get()
        self.app.map_model_search.set('aBrAmS')
        self.assertEqual(self.app.visual_combo['values'], (self.catalog.label('Tank_US'),))
        self.app.map_model_search.set('rifle_US')
        self.assertEqual(self.app.visual_combo['values'], (self.catalog.label('Rifle_US'),))
        self.app.map_model_search.set('no match')
        self.assertEqual(self.app.visual_combo['values'], '')
        self.assertEqual(self.app.fields['visual'].get(), selected)
        self.assertFalse(self.app.form_dirty)
        self.assertFalse(self.app.project.dirty)
        self.app.fields['name'].set('Renamed pawn')
        self.assertTrue(self.app.apply())
        self.assertEqual(self.app.project.node((0,))['definition']['strategic']['visual'], {'unit': 'Tank_US'})
        self.app.map_model_search.set('')
        self.assertIn(self.catalog.label('Tank_US'), self.app.visual_combo['values'])
        self.assertNotIn(self.catalog.label('Tank_SOV'), self.app.visual_combo['values'])

    def test_nation_checkboxes_filter_both_lists_and_allow_none(self):
        catalog = self.extend_nation_catalog()
        self.app.open()
        self.root.update()
        self.assertEqual({widget.cget('text') for widget in self.app.nation_frame.winfo_children()}, {'NL', 'US'})
        self.assertTrue(all(variable.get() for variable in self.app.nations['nato'].values()))
        self.app.fields['transport'].set(catalog.label('Truck_US'))
        self.app.nations['nato']['US'].set(False)
        self.assertEqual(set(self.app.catalog_tree.get_children()), {'Rifles_Dragon_NL', 'Truck_NL', 'A6E_Intruder_NL'})
        self.assertEqual(self.app.transport_combo['values'], ('', catalog.label('Truck_NL')))
        self.assertEqual(self.app.fields['transport'].get(), catalog.label('Truck_US'))
        self.app.nations['nato']['NL'].set(False)
        self.assertEqual(self.app.catalog_tree.get_children(), ())
        self.assertEqual(self.app.transport_combo['values'], ('',))
        self.assertFalse(self.app.project.dirty)

    def test_nation_checkboxes_change_with_side_and_remember_each_selection(self):
        self.extend_nation_catalog()
        self.app.open()
        self.app.nations['nato']['US'].set(False)
        self.app.side.set('pact')
        self.app.change_view()
        self.assertEqual({widget.cget('text') for widget in self.app.nation_frame.winfo_children()}, {'DDR', 'SOV'})
        self.assertTrue(all(variable.get() for variable in self.app.nations['pact'].values()))
        self.app.nations['pact']['SOV'].set(False)
        self.assertEqual(set(self.app.catalog_tree.get_children()), {'Tank_DDR', 'Truck_DDR'})
        self.app.side.set('nato')
        self.app.change_view()
        self.assertFalse(self.app.nations['nato']['US'].get())
        self.assertTrue(self.app.nations['nato']['NL'].get())
        self.app.mode.set('air')
        self.app.change_view()
        self.assertEqual(set(self.app.catalog_tree.get_children()), {'Rifles_Dragon_NL', 'Truck_NL', 'A6E_Intruder_NL'})
        self.app.side.set('pact')
        self.app.change_view()
        self.assertFalse(self.app.nations['pact']['SOV'].get())

    def test_nations_combine_with_force_category_and_search_filters(self):
        catalog = self.extend_nation_catalog()
        self.app.open()
        self.app.project.set_unit((0, 0, 0), 'Rifles_Dragon_NL', 'Truck_NL')
        self.app.only_force.set(True)
        self.app.nations['nato']['US'].set(False)
        self.assertEqual(set(self.app.catalog_tree.get_children()), {'Rifles_Dragon_NL', 'Truck_NL'})
        self.app.category.set('infantry')
        self.assertEqual(self.app.catalog_tree.get_children(), ('Rifles_Dragon_NL',))
        self.app.transport_search.set('US')
        self.assertEqual(self.app.transport_combo['values'], ('',))
        self.app.transport_search.set('NL')
        self.assertEqual(self.app.transport_combo['values'], ('', catalog.label('Truck_NL')))
        self.app.category.set('')
        self.app.search.set('A6E')
        self.assertEqual(self.app.catalog_tree.get_children(), ())
        self.app.only_force.set(False)
        self.assertEqual(self.app.catalog_tree.get_children(), ('A6E_Intruder_NL',))

    def test_required_transport_is_reported_and_add_is_rejected_without_changes(self):
        self.select((0, 0, 0))
        for unit in ('Rifle_US', 'Howitzer_US'):
            with self.subTest(unit=unit):
                self.app.catalog_tree.selection_set(unit)
                self.app.select_catalog()
                self.assertIn('Transport: required', self.app.unit_info.get())
                self.app.fields['transport'].set('')
                before = copy.deepcopy(self.app.project.documents)
                with patch('warno_ag.pawn_editor.messagebox.showerror') as error:
                    self.app.add_unit()
                self.assertIn('requires a transport', error.call_args.args[1])
                self.assertEqual(self.app.project.documents, before)
        self.app.fields['transport'].set(self.catalog.label('Truck_US'))
        self.app.add_unit()
        entry = self.app.project.node((0, 0, 0))['units'][-1]
        self.assertEqual(self.app.project.packs[entry['type']]['transport'], 'Truck_US')

    def test_add_weapon_team_uses_selected_transport(self):
        self.catalog = self.extend_weapon_team_catalog()
        self.app.open()
        for side, path, unit, transport in (
                ('nato', (0, 0, 0), 'HMGteam_M60_US', 'Truck_US'),
                ('pact', (2, 0, 0), 'HMGteam_AGS17_SOV', 'Truck_SOV')):
            with self.subTest(unit=unit):
                self.app.side.set(side)
                self.app.change_view()
                self.select(path)
                self.app.catalog_tree.selection_set(unit)
                self.app.select_catalog()
                self.assertIn('Transport: required', self.app.unit_info.get())
                self.app.fields['transport'].set(self.catalog.label(transport))
                self.app.add_unit()
                entry = self.app.project.node(path)['units'][-1]
                self.assertEqual(self.app.project.packs[entry['type']]['transport'], transport)

    def test_update_from_infantry_to_vehicle_omits_selected_transport(self):
        self.select((0, 0, 0))
        self.app.catalog_tree.selection_set('Rifle_US')
        self.app.fields['transport'].set(self.catalog.label('Truck_US'))
        self.app.add_unit()
        self.app.roster.selection_set('1')
        self.app.select_roster()
        self.app.catalog_tree.selection_set('Tank_US')
        self.app.select_catalog()
        self.assertIn('Transport: not used', self.app.unit_info.get())
        self.app.fields['transport'].set('stale transport label')
        self.app.add_unit(update=True)
        entry = self.app.project.node((0, 0, 0))['units'][1]
        self.assertIsNone(self.app.project.packs[entry['type']]['transport'])

    def test_force_checkbox_filters_both_lists_across_army_and_air(self):
        self.app.only_force.set(True)
        self.assertEqual(set(self.app.catalog_tree.get_children()), {'Tank_US', 'Jet_US'})
        self.assertEqual(self.app.transport_combo['values'], ('',))
        self.app.project.set_unit((1, 0, 0), 'Rifle_US', 'Truck_US')
        self.app.refresh_unit_lists()
        self.assertEqual(set(self.app.catalog_tree.get_children()), {'Tank_US', 'Jet_US', 'Rifle_US', 'Truck_US'})
        self.assertEqual(self.app.transport_combo['values'], ('', self.catalog.label('Truck_US')))
        self.app.category.set('infantry')
        self.assertEqual(self.app.catalog_tree.get_children(), ('Rifle_US',))
        self.assertEqual(self.app.transport_combo['values'], ('', self.catalog.label('Truck_US')))
        self.app.transport_search.set('no match')
        self.assertEqual(self.app.transport_combo['values'], ('',))
        self.app.transport_search.set('')
        self.app.category.set('')
        self.app.side.set('pact')
        self.app.change_view()
        self.assertEqual(set(self.app.catalog_tree.get_children()), {'Tank_SOV', 'Jet_SOV'})
        self.assertEqual(self.app.transport_combo['values'], ('',))
        self.app.mode.set('air')
        self.app.change_view()
        self.assertEqual(set(self.app.catalog_tree.get_children()), {'Tank_SOV', 'Jet_SOV'})

    def test_force_lists_update_when_last_roster_reference_is_removed(self):
        self.select((0, 0, 0))
        self.app.catalog_tree.selection_set('Rifle_US')
        self.app.fields['transport'].set(self.catalog.label('Truck_US'))
        self.app.add_unit()
        self.app.only_force.set(True)
        self.assertTrue(self.app.catalog_tree.exists('Rifle_US'))
        self.assertIn(self.catalog.label('Truck_US'), self.app.transport_combo['values'])
        self.app.roster.selection_set('1')
        self.app.remove_unit()
        self.assertFalse(self.app.catalog_tree.exists('Rifle_US'))
        self.assertFalse(self.app.catalog_tree.exists('Truck_US'))
        self.assertEqual(self.app.transport_combo['values'], ('',))
        self.app.only_force.set(False)
        self.assertTrue(self.app.catalog_tree.exists('Rifle_US'))
        self.assertIn(self.catalog.label('Truck_US'), self.app.transport_combo['values'])

    def test_invalid_strategic_properties_leave_original_intact(self):
        self.select((0,))
        original = copy.deepcopy(self.app.project.documents)
        self.app.fields['battle_role'].set('air_support')
        with patch('warno_ag.pawn_editor.messagebox.showerror'):
            self.assertFalse(self.app.apply())
        self.assertEqual(self.app.project.documents, original)

    def test_strategic_and_wing_properties_preserve_existing_fields(self):
        self.app.mode.set('air')
        self.app.change_view()
        self.select((3,))
        self.app.fields['availability'].set('event')
        self.app.fields['event'].set('blue_choice')
        self.app.fields['choice'].set('1')
        self.app.fields['withdraw_turn'].set('10')
        self.app.fields['losses'].set('20')
        self.assertTrue(self.app.apply())
        wing = self.app.project.wing(self.app.project.node((3,)))
        self.assertEqual(wing['available'], {'event': 'blue_choice', 'choice': 1})
        self.assertEqual(wing['withdraw_turn'], 10)
        self.assertEqual(wing['initial_losses'], {'max_percent': 20})
        self.app.project.validate(complete=True)


if __name__ == '__main__':
    unittest.main()
