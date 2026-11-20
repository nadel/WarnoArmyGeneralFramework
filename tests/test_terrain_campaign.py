import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import yaml

from warno_ag.strategic_map_contract import validate_campaign_grid
from warno_ag.terrain_campaign import campaign_objective_context
from warno_ag.terrain_project import TerrainProject


def write_yaml(path, document):
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding='utf-8')


class CampaignTerrainTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / 'terrain'
        (self.source / 'surface').mkdir(parents=True)
        (self.source / 'heightmap').mkdir()
        Image.new('RGB', (16, 16), 'green').save(self.source / 'surface/surface.png')
        Image.new('I;16', (16, 16)).save(self.source / 'heightmap/heightmap.png')
        cells = [{'row': r, 'column': c, 'terrain': 'StrategicPlain'}
                 for r in range(101) for c in range(101)]
        (self.source / 'surface/strategic-grid-cells.json').write_text(json.dumps(cells))
        (self.source / 'geodata.json').write_text(json.dumps({
            'render': {'grid_dimensions': {'width': 101, 'height': 101}},
            'bounds_wgs84': [10, 20, 11, 21], 'dem_source_sha256': 'a' * 64,
            'attribution': ['Example geographic attribution']}))
        self.project = TerrainProject.open(self.source)
        self.campaign = self.root / 'campaign'
        (self.campaign / 'artwork').mkdir(parents=True)
        write_yaml(self.campaign / 'campaign.yaml', {
            'id': 'example_campaign', 'turns': 20,
            'victory': {'nato_capture': 'red_goal', 'pact_capture': 'blue_goal', 'time_limit': 'pact'}})
        self.profile = {'bounds': [0, 0, 1310720, 1310720], 'script': {'root': 282},
            'strategic_map': {'id': 'keep_id', 'map_name': 'OldMap',
                'dimensions': {'width': 121, 'height': 95}, 'render_cases': {'width': 2, 'height': 2},
                'bounds': [0, 0, 1310720, 1310720], 'playable_bounds': [1, 1, 1000000, 1000000],
                'default_terrain': 'StrategicPlain', 'tactical_policy': 'terrain_pool'}}
        write_yaml(self.campaign / 'profile.yaml', self.profile)
        self.old_world = copy.deepcopy(self.project.world)
        self.old_world['map_name'] = 'OldMap'
        self.old_world['georeference']['bounds_wgs84'] = [8, 20, 9, 21]
        write_yaml(self.campaign / 'world.yaml', self.old_world)
        self.old_map = {'schema': 1, 'flags': [
            {'id': 'red_goal', 'position': [6500, 6500], 'initial_owner': 'pact',
             'name': {'en': 'Red town', 'ru': 'NA'}, 'capture_score': 20, 'hold_score': 2},
            {'id': 'blue_goal', 'position': [19500, 6500], 'initial_owner': 'nato',
             'name': {'en': 'Blue town', 'ru': 'NA'}, 'capture_score': 20, 'hold_score': 2}],
            'influence_sources': [{'position': [6500, 6500], 'side': 'pact', 'value': .7}],
            'waypoints': [{'id': 'keep_route', 'position': [6500, 6500]}], 'labels': [],
            'markers': [{'id': 'keep_marker', 'name': 'Keep marker', 'position': [6500, 6500]}],
            'strategic_grid': copy.deepcopy(self.project.map['strategic_grid'])}
        write_yaml(self.campaign / 'map.yaml', self.old_map)
        write_yaml(self.campaign / 'deployments.yaml', {'schema': 1, 'deployments': [
            {'id': 'unit', 'position': [6500, 6500]}]})
        write_yaml(self.campaign / 'aviation.yaml', {'schema': 1, 'airfields': [
            {'id': 'airbase', 'position': [19500, 6500]}], 'wings': [{'battalion': 'keep_wing'}]})
        write_yaml(self.campaign / 'localization.yaml', {
            'schema': 1, 'source_language': 'en', 'translations': {'fr': {'Existing': 'Keep translation'}}})
        (self.campaign / 'artwork/heightmap.png').write_bytes(b'previous heightmap')
        (self.campaign / 'artwork/surface.png').write_bytes(b'previous surface')

    def read(self, name):
        return yaml.safe_load((self.campaign / name).read_text(encoding='utf-8'))

    def objective_settings(self, **changes):
        return {'defender': 'nato', 'pact_capture': 'blue_goal', 'nato_capture': 'red_goal',
                'turns': 30, 'score_to_win': 250, **changes}

    def test_objectives_use_merged_flag_ids_and_export_with_backup_and_localization(self):
        original = (self.campaign / 'campaign.yaml').read_bytes()
        self.project.apply('flags', [(0, 0)], side='pact', text='New Red Objective')
        campaign, merged = campaign_objective_context(self.project, self.campaign)
        self.assertEqual(merged['flags'][0]['id'], 'red_goal')
        self.assertEqual(campaign, self.read('campaign.yaml'))
        report = self.project.export_to_campaign(self.campaign, objectives=self.objective_settings())
        campaign = self.read('campaign.yaml')
        self.assertEqual(campaign['turns'], 30)
        self.assertEqual(campaign['score_to_win'], 250)
        self.assertEqual(campaign['victory'], {
            'nato_capture': 'red_goal', 'pact_capture': 'blue_goal', 'time_limit': 'nato'})
        self.assertIn('campaign.yaml', report['changed_files'])
        self.assertEqual((self.campaign / report['backup_directory'] / 'campaign.yaml').read_bytes(), original)
        translations = self.read('localization.yaml')['translations']['fr']
        self.assertEqual(translations['New Red Objective'], 'NA')
        self.assertEqual(translations['NATO: capture New Red Objective'], 'NA')
        self.assertEqual(translations['PACT: capture Blue town'], 'NA')

    def test_invalid_objective_settings_write_nothing(self):
        original = {path: path.read_bytes() for path in self.campaign.rglob('*') if path.is_file()}
        for changes in ({'defender': 'draw'}, {'nato_capture': 'blue_goal'},
                        {'pact_capture': 'missing'}, {'turns': 1}, {'turns': True},
                        {'score_to_win': 0}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.project.export_to_campaign(self.campaign, objectives=self.objective_settings(**changes))
            self.assertEqual({path: path.read_bytes() for path in self.campaign.rglob('*') if path.is_file()}, original)

    def test_objective_export_rolls_back_campaign_when_later_write_fails(self):
        before = {path: path.read_bytes() for path in self.campaign.rglob('*') if path.is_file()}
        from warno_ag.terrain_campaign import os
        replace = os.replace
        failed = False

        def fail_localization(source, destination):
            nonlocal failed
            if Path(destination).name == 'localization.yaml' and not failed:
                failed = True
                raise PermissionError('simulated localization failure')
            return replace(source, destination)

        with patch('warno_ag.terrain_campaign.os.replace', side_effect=fail_localization):
            with self.assertRaises(PermissionError):
                self.project.export_to_campaign(self.campaign, objectives=self.objective_settings())
        for path, raw in before.items():
            self.assertEqual(path.read_bytes(), raw)

    def test_export_synchronizes_assets_geometry_and_preserves_campaign_content(self):
        original_world = (self.campaign / 'world.yaml').read_bytes()
        untouched = {name: (self.campaign / name).read_bytes()
                     for name in ('campaign.yaml', 'deployments.yaml', 'aviation.yaml')}
        report = self.project.export_to_campaign(self.campaign)
        profile, world, map_data = (self.read(name + '.yaml') for name in ('profile', 'world', 'map'))
        self.assertEqual(profile['script'], self.profile['script'])
        self.assertEqual(profile['strategic_map']['id'], 'keep_id')
        self.assertEqual(profile['strategic_map']['dimensions'], {'width': 101, 'height': 101})
        self.assertEqual(profile['bounds'], world['bounds'])
        self.assertEqual(profile['strategic_map']['playable_bounds'], map_data['strategic_grid']['bounds'])
        self.assertEqual(profile['strategic_map']['render_cases'], world['render_cases'])
        self.assertEqual(profile['strategic_map']['map_name'], world['map_name'])
        self.assertEqual(world['map_name'], report['map_name'])
        self.assertNotEqual(world['map_name'], 'OldMap')
        self.assertEqual(world['heightmap']['file'], 'artwork/heightmap.png')
        self.assertEqual(world['surface']['file'], 'artwork/surface.png')
        self.assertEqual(map_data['flags'], self.old_map['flags'])
        self.assertEqual(map_data['waypoints'], self.old_map['waypoints'])
        self.assertEqual(map_data['markers'], self.old_map['markers'])
        self.assertEqual(map_data['influence_sources'], self.old_map['influence_sources'])
        for name, original in untouched.items():
            self.assertEqual((self.campaign / name).read_bytes(), original)
        for key in ('heightmap', 'surface'):
            self.assertEqual((self.campaign / f'artwork/{key}.png').read_bytes(),
                             (self.source / f'{key}/{key}.png').read_bytes())
        provenance = self.read('GEODATA.json')
        self.assertEqual(provenance['georeference'], world['georeference'])
        self.assertEqual(provenance['attribution'], ['Example geographic attribution'])
        self.assertTrue(report['geographic_bounds_changed'])
        self.assertIn('unit', {r['id'] for r in report['placement_review']})
        self.assertIn('airbase', {r['id'] for r in report['placement_review']})
        backup = self.campaign / report['backup_directory']
        self.assertEqual((backup / 'world.yaml').read_bytes(), original_world)
        self.assertEqual((backup / 'artwork/surface.png').read_bytes(), b'previous surface')

    def load_placements(self):
        from warno_ag.terrain_units import CampaignUnits
        deployment = self.read('deployments.yaml')
        deployment['deployments'][0].update(side='pact', fatigue=3)
        aviation = self.read('aviation.yaml')
        aviation['airfields'][0].update(side='nato', country='US', name={'en': 'Base', 'ru': 'NA'})
        write_yaml(self.campaign / 'deployments.yaml', deployment)
        write_yaml(self.campaign / 'aviation.yaml', aviation)
        self.project.campaign_units = CampaignUnits(self.campaign)
        return self.project.campaign_units

    def test_loaded_campaign_export_updates_only_moved_positions_and_backs_them_up(self):
        units = self.load_placements()
        before = {name: (self.campaign / name).read_bytes()
                  for name in ('aviation.yaml', 'deployments.yaml')}
        units.move(('army', 'unit'), (10, 10), self.project)
        units.move(('aviation', 'airbase'), (20, 20), self.project)
        report = self.project.export_to_campaign(self.campaign)
        self.assertFalse(units.dirty)
        self.assertEqual(self.read('deployments.yaml')['deployments'][0],
            {'id': 'unit', 'side': 'pact', 'fatigue': 3,
             'position': list(self.project.grid.cell_center(10, 10))})
        self.assertEqual(self.read('aviation.yaml')['airfields'][0]['position'],
                         list(self.project.grid.cell_center(20, 20)))
        self.assertEqual(self.read('aviation.yaml')['wings'], [{'battalion': 'keep_wing'}])
        backup = self.campaign / report['backup_directory']
        for name, raw in before.items():
            self.assertIn(name, report['changed_files'])
            self.assertEqual((backup / name).read_bytes(), raw)
        self.assertEqual(self.project.export_to_campaign(self.campaign)['changed_files'], [])
        self.assertEqual(next(row for row in report['placement_review'] if row['id'] == 'unit')['position'],
                         list(self.project.grid.cell_center(10, 10)))

    def test_campaign_unit_edits_after_loading_are_not_overwritten(self):
        units = self.load_placements()
        units.move(('army', 'unit'), (10, 10), self.project)
        path = self.campaign / 'deployments.yaml'
        external = path.read_bytes() + b'\n# External edit\n'
        path.write_bytes(external)
        world = (self.campaign / 'world.yaml').read_bytes()
        with self.assertRaisesRegex(ValueError, 'changed since'):
            self.project.export_to_campaign(self.campaign)
        self.assertEqual(path.read_bytes(), external)
        self.assertEqual((self.campaign / 'world.yaml').read_bytes(), world)
        self.assertTrue(units.dirty)

    def test_failed_export_restores_unit_files_and_keeps_moves_unsaved(self):
        units = self.load_placements()
        units.move(('army', 'unit'), (10, 10), self.project)
        units.move(('aviation', 'airbase'), (20, 20), self.project)
        before = {name: (self.campaign / name).read_bytes()
                  for name in ('aviation.yaml', 'deployments.yaml', 'world.yaml')}
        replace = os.replace
        def fail_report(src, dst):
            if Path(dst).name == 'terrain-export.json':
                raise PermissionError('simulated report failure')
            return replace(src, dst)
        with patch('warno_ag.terrain_campaign.os.replace', side_effect=fail_report):
            with self.assertRaises(PermissionError):
                self.project.export_to_campaign(self.campaign)
        for name, raw in before.items():
            self.assertEqual((self.campaign / name).read_bytes(), raw)
        self.assertTrue(units.dirty)

    def test_map_identity_is_stable_for_repeats_and_annotations_but_changes_for_bake_inputs(self):
        self.project.apply('strategic_grid', [(10, 10)], terrain='StrategicForest')
        first = self.project.export_to_campaign(self.campaign)
        world = (self.campaign / 'world.yaml').read_bytes()
        second = self.project.export_to_campaign(self.campaign)
        self.assertEqual(first['map_name'], second['map_name'])
        self.assertEqual(second['changed_files'], [])
        self.assertEqual(world, (self.campaign / 'world.yaml').read_bytes())
        self.project.apply('labels', [(5, 5)], text='New town')
        self.assertEqual(first['map_name'], self.project.export_to_campaign(self.campaign)['map_name'])
        self.project.apply('road', [(10, 10)], road=True)
        third = self.project.export_to_campaign(self.campaign)
        self.assertNotEqual(first['map_name'], third['map_name'])
        self.assertEqual(third['scenery_objects'], 0)
        Image.new('RGB', (16, 16), 'blue').save(self.source / 'surface/surface.png')
        self.assertNotEqual(third['map_name'], self.project.export_to_campaign(self.campaign)['map_name'])

    def test_reopening_campaign_keeps_identity_provenance_and_allows_explicit_deletion(self):
        first = self.project.export_to_campaign(self.campaign)
        reopened = TerrainProject.open(self.campaign)
        second = reopened.export_to_campaign(self.campaign)
        self.assertEqual(first['map_name'], second['map_name'])
        self.assertEqual(self.read('GEODATA.json')['attribution'], ['Example geographic attribution'])
        reopened.apply('waypoints', [(0, 0)], text='')
        reopened.export_to_campaign(self.campaign)
        self.assertEqual(self.read('map.yaml')['waypoints'], [])

    def test_cell_updates_keep_objective_ids_and_add_na_translations(self):
        self.project.apply('flags', [(0, 0)], side='pact', capture_score=50)
        self.project.apply('labels', [(0, 0)], text='Updated Town')
        self.project.export_to_campaign(self.campaign)
        flag = self.read('map.yaml')['flags'][0]
        self.assertEqual(flag['id'], 'red_goal')
        self.assertEqual(flag['capture_score'], 50)
        translations = self.read('localization.yaml')['translations']['fr']
        self.assertEqual(translations['Existing'], 'Keep translation')
        self.assertEqual(translations['Updated Town'], 'NA')
        self.assertEqual(flag['name']['en'], 'Red town')
        self.assertEqual(translations['NATO: capture Red town'], 'NA')

    def test_new_water_and_bounds_changes_report_placements_without_moving_them(self):
        self.old_world['georeference'] = copy.deepcopy(self.project.world['georeference'])
        write_yaml(self.campaign / 'world.yaml', self.old_world)
        self.project.apply('strategic_grid', [(0, 0)], terrain='StrategicWater')
        report = self.project.export_to_campaign(self.campaign)
        self.assertFalse(report['geographic_bounds_changed'])
        unit = next(row for row in report['placement_review'] if row['id'] == 'unit')
        self.assertEqual(unit['position'], [6500, 6500])
        self.assertEqual(unit['reasons'], ['Position is on water in the new terrain'])

    def test_scale_propagates_to_campaign_files_and_scale_change_flags_review(self):
        self.old_world['georeference'] = copy.deepcopy(self.project.world['georeference'])
        write_yaml(self.campaign / 'world.yaml', self.old_world)
        self.project.world['georeference']['scale'] = 4
        report = self.project.export_to_campaign(self.campaign)
        self.assertTrue(report['geographic_bounds_changed'])
        self.assertEqual(report['georeference']['scale'], 4)
        self.assertEqual(self.read('world.yaml')['georeference']['scale'], 4)
        self.assertEqual(self.read('GEODATA.json')['georeference']['scale'], 4)
        self.assertEqual(self.read('terrain-export.json')['georeference']['scale'], 4)
        unit = next(row for row in report['placement_review'] if row['id'] == 'unit')
        self.assertIn('Geographic bounds or orientation changed', unit['reasons'])
        repeat = self.project.export_to_campaign(self.campaign)
        self.assertFalse(repeat['geographic_bounds_changed'])

    def test_failed_replace_rolls_back_every_written_file(self):
        before = {str(path.relative_to(self.campaign)): path.read_bytes()
                  for path in self.campaign.rglob('*') if path.is_file()}
        replace = os.replace
        failed = False
        def fail_profile(src, dst):
            nonlocal failed
            if Path(dst).name == 'profile.yaml' and not failed:
                failed = True
                raise PermissionError('simulated replace failure')
            return replace(src, dst)
        with patch('warno_ag.terrain_campaign.os.replace', side_effect=fail_profile):
            with self.assertRaises(PermissionError):
                self.project.export_to_campaign(self.campaign)
        for name, raw in before.items():
            self.assertEqual((self.campaign / name).read_bytes(), raw)
        self.assertFalse((self.campaign / 'GEODATA.json').exists())
        self.assertFalse((self.campaign / 'terrain-export.json').exists())

    def test_concurrent_campaign_edits_are_not_overwritten(self):
        generate = self.project.generate_objects
        path = self.campaign / 'campaign.yaml'
        updated = path.read_bytes() + b'\n# Edited while exporting\n'
        def edit_during_export(rng):
            path.write_bytes(updated)
            return generate(rng)
        original_map = (self.campaign / 'map.yaml').read_bytes()
        with patch.object(self.project, 'generate_objects', side_effect=edit_during_export):
            with self.assertRaisesRegex(ValueError, 'changed during export'):
                self.project.export_to_campaign(self.campaign)
        self.assertEqual(path.read_bytes(), updated)
        self.assertEqual((self.campaign / 'map.yaml').read_bytes(), original_map)

    def test_invalid_destination_and_grid_fail_before_writing(self):
        with self.assertRaisesRegex(ValueError, 'Campaign folder must contain'):
            self.project.export_to_campaign(self.source)
        self.project.map['strategic_grid']['dimensions'] = {'width': 121, 'height': 95}
        with self.assertRaisesRegex(ValueError, '101 x 101'):
            self.project.export_to_campaign(self.campaign)
        self.assertFalse((self.campaign / 'terrain-export.json').exists())

    def test_cross_layer_id_conflict_is_rejected_without_changing_the_campaign(self):
        self.project.apply('flags', [(10, 10)], side='pact')
        self.project.map['flags'][0]['id'] = 'keep_route'
        original = (self.campaign / 'map.yaml').read_bytes()
        with self.assertRaisesRegex(ValueError, 'duplicate IDs'):
            self.project.export_to_campaign(self.campaign)
        self.assertEqual((self.campaign / 'map.yaml').read_bytes(), original)


class CampaignGridValidationTests(unittest.TestCase):
    def contract(self):
        return {'id': 'example', 'map_name': 'Example', 'dimensions': {'width': 101, 'height': 101},
                'render_cases': {'width': 2, 'height': 2}, 'bounds': [0, 0, 1310720, 1310720],
                'default_terrain': 'StrategicPlain', 'tactical_policy': 'terrain_pool'}

    def test_native_grid_is_accepted(self):
        validate_campaign_grid(self.contract(), {'dimensions': {'width': 101, 'height': 101}})

    def test_crashing_profile_and_mismatched_terrain_grid_are_rejected(self):
        contract = self.contract()
        contract['dimensions'] = {'width': 121, 'height': 95}
        with self.assertRaisesRegex(ValueError, 'strategic_map.dimensions must be 101 x 101'):
            validate_campaign_grid(contract)
        with self.assertRaisesRegex(ValueError, 'strategic_grid.dimensions must be 101 x 101'):
            validate_campaign_grid(self.contract(), {'dimensions': {'width': 121, 'height': 95}})

    def test_small_playable_rectangle_cannot_hide_unsafe_sampling(self):
        contract = self.contract()
        contract['playable_bounds'] = [0, 0, 624000, 715000]
        with self.assertRaisesRegex(ValueError, 'native movement-cell centers'):
            validate_campaign_grid(contract)

    def test_public_compiler_rejects_bad_geometry_before_catalog_loading(self):
        from warno_ag.authoring import compile_campaign
        root = Path(__file__).resolve().parents[1]
        source = root / 'campaigns/dcs_template'
        with tempfile.TemporaryDirectory() as directory:
            profile = yaml.safe_load((source / 'profile.yaml').read_text(encoding='utf-8'))
            profile['strategic_map']['dimensions'] = {'width': 121, 'height': 95}
            path = Path(directory) / 'profile.yaml'
            write_yaml(path, profile)
            with self.assertRaisesRegex(ValueError, '101 x 101'):
                compile_campaign(source, path)


if __name__ == '__main__':
    unittest.main()
