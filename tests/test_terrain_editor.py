"""Authoring, export safety, layer rendering and desktop interaction checks."""
import copy
import json
import os
from pathlib import Path
import random
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import yaml

from warno_ag.terrain_project import (ENTRY_KEYS, SEMIURBAN_BUILDINGS, TREES,
                                      URBAN_BUILDINGS, TerrainProject, latest_pair)


class TerrainFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / 'test_region'
        (self.folder / 'surface').mkdir(parents=True)
        (self.folder / 'heightmap').mkdir()
        # The model checks asset paths; raster decoding is tested separately below.
        (self.folder / 'surface/surface.png').write_bytes(b'surface')
        (self.folder / 'heightmap/heightmap.png').write_bytes(b'heightmap')
        cells = [{'row': row, 'column': column, 'terrain': 'StrategicPlain'}
                 for row in range(2) for column in range(3)]
        (self.folder / 'surface/strategic-grid-cells.json').write_text(json.dumps(cells))
        (self.folder / 'geodata.json').write_text(json.dumps({
            'raster_origin': 'northwest', 'surface': 'surface/surface.png',
            'heightmap': 'heightmap/heightmap.png',
            'strategic_grid_cells': 'surface/strategic-grid-cells.json',
            'render': {'grid_dimensions': {'width': 3, 'height': 2}}}))
        self.project = TerrainProject.open(self.folder)


class TerrainProjectTests(TerrainFixture):
    def test_flag_name_and_matching_influence_follow_owner_edits(self):
        p = self.project
        cell = (0, 1)
        p.apply('flags', [cell], side='nato', text='Blue Objective')
        identifier = p.entries_at('flags', cell)[0]['id']
        self.assertEqual(p.entries_at('flags', cell)[0]['name'], {'en': 'Blue Objective', 'ru': 'NA'})
        self.assertEqual(p.entries_at('influence', cell), [
            {'position': list(p.grid.cell_center(*cell)), 'side': 'nato', 'value': .3}])
        p.apply('flags', [cell], side='pact', text='Captured Objective')
        self.assertEqual(p.entries_at('flags', cell)[0]['id'], identifier)
        self.assertEqual(p.entries_at('influence', cell)[0]['side'], 'pact')
        self.assertEqual(len(p.entries_at('influence', cell)), 1)
        p.apply('flags', [cell], side='none')
        self.assertEqual(p.entries_at('flags', cell), [])
        self.assertEqual(p.entries_at('influence', cell)[0]['side'], 'pact')

    def test_import_geometry_and_cell_boundaries_are_northwest_origin(self):
        p = self.project
        self.assertEqual((p.grid.width, p.grid.height), (3, 2))
        self.assertEqual(p.world['bounds'], [0, 0, 1310720, 1310720])
        for cell in p.cells:
            self.assertEqual(p.cell_at(*p.grid.cell_center(*cell)), cell)
        self.assertEqual(p.cell_at(0, 0), (0, 0))
        self.assertEqual(p.cell_at(1310719, 1310719), (1, 2))
        self.assertIsNone(p.cell_at(1310720, 1))
        self.assertIsNone(p.cell_at(-1, 1))

    def test_all_point_layers_create_update_and_remove(self):
        p = self.project
        cell = (1, 2)
        for layer in ('influence', 'flags'):
            p.apply(layer, [cell], side='pact')
            self.assertEqual(p.color(layer, cell), '#e33e3e')
            p.apply(layer, [cell], side='nato')
            self.assertEqual(p.color(layer, cell), '#397be8')
            self.assertEqual(len(p.entries_at(layer, cell)), 1)
        influence = p.entries_at('influence', cell)[0]
        self.assertEqual(influence['value'], 0.3)
        self.assertEqual(influence['position'], list(p.grid.cell_center(*cell)))
        flag = p.entries_at('flags', cell)[0]
        self.assertEqual((flag['capture_score'], flag['hold_score']), (20, 2))
        self.assertEqual(flag['name']['ru'], 'NA')
        p.apply('flags', [cell], side='nato', capture_score=50, hold_score=0)
        self.assertEqual(p.entries_at('flags', cell)[0]['capture_score'], 50)
        p.apply('labels', [cell], text='Town 42')
        self.assertEqual(p.entries_at('labels', cell)[0]['text'], {'en': 'Town 42', 'ru': 'NA'})
        p.apply('waypoints', [cell], text='town_42')
        self.assertEqual(p.entries_at('waypoints', cell)[0]['id'], 'town_42')
        for layer in ENTRY_KEYS:
            p.apply(layer, [cell])
            self.assertEqual(p.entries_at(layer, cell), [])
            self.assertIsNone(p.color(layer, cell))

    def test_bulk_terrain_roads_and_rejected_edits_are_atomic(self):
        p = self.project
        selected = [(0, 0), (1, 2)]
        p.apply('strategic_grid', selected, terrain='StrategicForest')
        p.apply('road', selected, road=True)
        self.assertTrue(all(p.cells[cell]['road'] for cell in selected))
        p.apply('road', selected, road=False)
        self.assertTrue(all(not p.cells[cell]['road'] for cell in selected))
        p.apply('road', selected, road=True)
        p.apply('strategic_grid', [(1, 2)], terrain='StrategicWater')
        self.assertFalse(p.cells[(1, 2)].get('road'))
        before = copy.deepcopy(p.map)
        for layer, options in [('road', {'road': True}), ('flags', {'side': 'pact'}),
                               ('strategic_grid', {'terrain': 'StrategicMountain'})]:
            with self.subTest(layer=layer), self.assertRaises(ValueError):
                p.apply(layer, selected, **options)
            self.assertEqual(p.map, before)

    def test_waypoint_validation_and_cross_layer_id_collisions(self):
        p = self.project
        p.apply('waypoints', [(0, 0)], text='checkpoint_1')
        for text in ('Has_Caps', 'with space', '_start', 'two__underscores', '1start', 'end_'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                p.apply('waypoints', [(0, 0)], text=text)
        with self.assertRaises(ValueError):
            p.apply('waypoints', [(1, 0)], text='checkpoint_1')
        p.apply('waypoints', [(0, 0)], text='checkpoint_1')  # Same entry can keep its ID.
        p.apply('flags', [(1, 1)], side='pact')
        with self.assertRaises(ValueError):
            p.apply('waypoints', [(0, 0)], text='flag_r1c1')
        with self.assertRaises(ValueError):
            p.apply('labels', [(0, 0)], text='bad!')
        for value in (-1, 2.5, True):
            with self.assertRaises(ValueError):
                p.apply('flags', [(1, 1)], side='pact', capture_score=value)

    def test_scenery_counts_assets_positions_and_randomness(self):
        p = self.project
        for cell, terrain in [((0, 0), 'StrategicForest'), ((0, 1), 'StrategicForest'),
                              ((0, 2), 'StrategicUrban'), ((1, 0), 'StrategicSemiUrban')]:
            p.apply('strategic_grid', [cell], terrain=terrain)
        p.apply('road', [(0, 1), (0, 2), (1, 0)], road=True)
        objects = p.generate_objects(random.Random(123))
        self.assertEqual(len(objects), 21)
        self.assertEqual(len({obj['id'] for obj in objects}), 21)
        expected = {(0, 0): (9, TREES), (0, 2): (9, URBAN_BUILDINGS),
                    (1, 0): (3, SEMIURBAN_BUILDINGS)}
        counts = dict.fromkeys(expected, 0)
        for obj in objects:
            cell = p.cell_at(*obj['position'])
            counts[cell] += 1
            self.assertIn(obj['asset'], expected[cell][1])
            self.assertTrue(0 <= obj['rotation_degrees'] < 360)
            self.assertEqual((obj['scale'], obj['ground_offset_lbu']), (1, 0))
        self.assertEqual(counts, {cell: spec[0] for cell, spec in expected.items()})
        self.assertEqual(objects, p.generate_objects(random.Random(123)))
        self.assertNotEqual(objects, p.generate_objects(random.Random(321)))

    def test_export_pair_numbering_reopen_and_unrelated_data_preserved(self):
        p = self.project
        p.map['markers'] = [{'id': 'keep', 'position': [1, 1], 'name': 'Keep'}]
        p.apply('influence', [(0, 0)], side='pact')
        p.map['influence_sources'][0]['value'] = 0.9
        p.apply('waypoints', [(1, 2)], text='first_waypoint')
        paths, count = p.export(random.Random(1))
        self.assertEqual([path.name for path in paths], ['world.yaml', 'map.yaml'])
        self.assertEqual(count, 0)
        originals = [path.read_bytes() for path in paths]
        # A single conflicting name occupies the whole numeric pair.
        (self.folder / 'map-1.yaml').write_text('do not overwrite')
        paths2, _ = p.export()
        self.assertEqual([path.name for path in paths2], ['world-2.yaml', 'map-2.yaml'])
        self.assertEqual([path.read_bytes() for path in paths], originals)
        self.assertEqual((self.folder / 'map-1.yaml').read_text(), 'do not overwrite')
        self.assertEqual(latest_pair(self.folder), paths2)
        reopened = TerrainProject.open(self.folder)
        self.assertEqual(reopened.source_pair, paths2)
        self.assertEqual(reopened.entries_at('influence', (0, 0))[0]['value'], 0.3)
        self.assertEqual(reopened.entries_at('waypoints', (1, 2))[0]['id'], 'first_waypoint')
        self.assertEqual(reopened.map['markers'], p.map['markers'])
        self.assertEqual(reopened.grid.bounds, p.grid.bounds)

    def test_export_reservation_failure_cleans_only_its_own_files(self):
        original_open = Path.open

        def failing_open(path, mode='r', *args, **kwargs):
            if path.name == 'map.yaml' and mode == 'x':
                raise PermissionError('simulated write failure')
            return original_open(path, mode, *args, **kwargs)

        with patch.object(Path, 'open', failing_open), self.assertRaises(PermissionError):
            self.project.export()
        self.assertFalse((self.folder / 'world.yaml').exists())
        self.assertFalse((self.folder / 'map.yaml').exists())
        self.assertTrue((self.folder / 'surface/surface.png').exists())

    def test_export_reservation_race_skips_pair_without_overwriting(self):
        original_open = Path.open

        def racing_open(path, mode='r', *args, **kwargs):
            if path.name == 'map.yaml' and mode == 'x':
                with original_open(path, 'w') as stream:
                    stream.write('another writer')
                raise FileExistsError('simulated collision')
            return original_open(path, mode, *args, **kwargs)

        with patch.object(Path, 'open', racing_open):
            paths, _ = self.project.export()
        self.assertEqual(paths[0].name, 'world-1.yaml')
        self.assertFalse((self.folder / 'world.yaml').exists())
        self.assertEqual((self.folder / 'map.yaml').read_text(), 'another writer')

    def test_geometry_changes_rescale_positions_without_changing_cells(self):
        p = self.project
        p.apply('labels', [(1, 2)], text='Town')
        p.set_render_cases(3, 2)
        self.assertEqual(p.world['bounds'], [0, 0, 1966080, 1310720])
        position = p.entries_at('labels', (1, 2))[0]['position']
        self.assertEqual(position, list(p.grid.cell_center(1, 2)))
        p.export()
        reopened = TerrainProject.open(self.folder)
        with self.assertRaises(ValueError):
            reopened.set_render_cases(2, 2)

    def test_non_full_grid_positions_and_multiple_entries_survive_until_edited(self):
        p = self.project
        data = copy.deepcopy(p.map)
        data['strategic_grid']['bounds'] = [100, 200, 1000, 800]
        data['labels'] = [
            {'id': name, 'position': position, 'text': {'en': name, 'ru': 'NA'}, 'size': 'medium'}
            for name, position in [('outside', [50, 50]), ('first', [150, 250]), ('second', [200, 275])]]
        p = TerrainProject(self.folder, p.world, data)
        self.assertEqual(len(p.entries_at('labels', (0, 0))), 2)
        self.assertEqual(p.grid.cell_center(0, 0), (250, 350))
        p.apply('labels', [(0, 0)], text='New')
        self.assertEqual(len(p.map['labels']), 2)
        self.assertEqual(p.map['labels'][0]['id'], 'outside')
        self.assertEqual(p.entries_at('labels', (0, 0))[0]['id'], 'first')

    def test_incomplete_or_legacy_imports_fail_with_clear_error(self):
        (self.folder / 'map.yaml').write_text('schema: 1')
        with self.assertRaisesRegex(ValueError, 'Both world.yaml and map.yaml'):
            TerrainProject.open(self.folder)
        (self.folder / 'map.yaml').unlink()
        report = json.loads((self.folder / 'geodata.json').read_text())
        report['raster_origin'] = 'southwest'
        (self.folder / 'geodata.json').write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, 'northwest'):
            TerrainProject.open(self.folder)

    def test_scale_metadata_loads_exports_reopens_and_rejects_invalid_values(self):
        report = json.loads((self.folder / 'geodata.json').read_text())
        report.update(bounds_wgs84=[34.73823333, 30.83900938, 41.27105398, 36.2828],
                      dem_source_sha256='a' * 64, scale=4)
        (self.folder / 'geodata.json').write_text(json.dumps(report))
        loaded = TerrainProject.open(self.folder)
        self.assertEqual(loaded.world['georeference']['scale'], 4)
        loaded.export()
        reopened = TerrainProject.open(self.folder)
        self.assertEqual(reopened.world['georeference']['scale'], 4)
        for bad_scale in (0, 7, -1, 1.5, True, '4'):
            with self.subTest(bad_scale=bad_scale):
                bad_world = copy.deepcopy(reopened.world)
                bad_world['georeference']['scale'] = bad_scale
                (self.folder / 'world.yaml').write_text(yaml.safe_dump(bad_world), encoding='utf-8')
                with self.assertRaises(ValueError):
                    TerrainProject.open(self.folder)


class TerrainMapRenderingTests(TerrainFixture):
    def test_marker_positions_colors_and_visibility_are_independent(self):
        from PIL import Image, ImageChops
        from warno_ag.terrain_editor import render_map
        p = self.project
        cell = (0, 0)
        p.apply('road', [cell], road=True)
        p.apply('flags', [cell], side='pact')
        p.apply('labels', [cell], text='Town')
        p.apply('waypoints', [cell], text='town')
        background = Image.new('RGB', (300, 200), '#aaaaaa')
        baseline = render_map(p, background, [], background.size)
        regions = {'road': (25, 25, 75, 75), 'flags': (75, 75, 100, 100),
                   'labels': (0, 75, 25, 100), 'waypoints': (0, 0, 25, 25)}
        combined = render_map(p, background, regions, background.size)
        for layer, region in regions.items():
            with self.subTest(layer=layer):
                single = render_map(p, background, layer, background.size)
                difference = ImageChops.difference(single, baseline).getbbox()
                self.assertIsNotNone(difference)
                self.assertGreaterEqual(difference[0], region[0])
                self.assertGreaterEqual(difference[1], region[1])
                self.assertLessEqual(difference[2], region[2])
                self.assertLessEqual(difference[3], region[3])
                self.assertEqual(combined.crop(region).tobytes(), single.crop(region).tobytes())
                hidden = render_map(p, background, set(regions) - {layer}, background.size)
                self.assertEqual(hidden.crop(region).tobytes(), baseline.crop(region).tobytes())
        self.assertEqual(combined.getpixel((50, 50)), (0, 0, 0))
        self.assertIn((255, 255, 255), combined.crop(regions['waypoints']).getdata())
        for side, expected in [('pact', (227, 62, 62)), ('nato', (57, 123, 232))]:
            p.apply('flags', [cell], side=side)
            rendered = render_map(p, background, regions, background.size)
            self.assertIn(expected, rendered.crop(regions['flags']).getdata())

    def test_markers_coexist_with_tints_and_respect_inset_world_geometry(self):
        from PIL import Image, ImageChops
        from warno_ag.terrain_editor import render_map
        p = self.project
        p.apply('influence', [(0, 0)], side='nato')
        p.apply('road', [(0, 0)], road=True)
        p.apply('flags', [(0, 0)], side='pact')
        p.apply('labels', [(0, 0)], text='Town')
        p.apply('waypoints', [(0, 0)], text='town')
        background = Image.new('RGB', (300, 200), '#aaaaaa')
        fills = render_map(p, background, ['strategic_grid', 'influence'], background.size)
        all_layers = render_map(p, background, ('strategic_grid', 'influence', 'road',
                                               'flags', 'labels', 'waypoints'), background.size)
        self.assertNotEqual(fills.getpixel((25, 50)), (170, 170, 170))
        self.assertEqual(all_layers.getpixel((25, 50)), fills.getpixel((25, 50)))
        for region in ((25, 25, 75, 75), (75, 75, 100, 100), (0, 75, 25, 100), (0, 0, 25, 25)):
            self.assertIsNotNone(ImageChops.difference(all_layers.crop(region), fills.crop(region)).getbbox())
        data = copy.deepcopy(p.map)
        data['strategic_grid']['bounds'] = [655360, 655360, 1310720, 1310720]
        inset = TerrainProject(self.folder, p.world, data)
        rendered = render_map(inset, background, 'strategic_grid', background.size)
        self.assertEqual(rendered.getpixel((50, 50)), (170, 170, 170))
        self.assertNotEqual(rendered.getpixel((175, 125)), (170, 170, 170))
        # Road coordinates follow the inset grid, independent of the world extent.
        road = render_map(inset, background, 'road', background.size)
        self.assertEqual(road.getpixel((175, 125)), (0, 0, 0))
        self.assertEqual(road.getpixel((50, 50)), (170, 170, 170))

    def test_cursor_segments_include_skipped_cells_and_clip_to_grid(self):
        from warno_ag.terrain_editor import cells_on_segment
        p = self.project
        start = p.grid.cell_center(0, 0)
        end = p.grid.cell_center(0, 2)
        self.assertEqual(cells_on_segment(p, start, end), {(0, 0), (0, 1), (0, 2)})
        self.assertEqual(cells_on_segment(p, end, start), {(0, 0), (0, 1), (0, 2)})
        self.assertEqual(cells_on_segment(p, start, start), {(0, 0)})
        self.assertEqual(cells_on_segment(p, (-100, start[1]), (1500000, start[1])),
                         {(0, 0), (0, 1), (0, 2)})
        self.assertEqual(cells_on_segment(p, (-100, -100), (-1, -1)), set())
        self.assertEqual(cells_on_segment(p, start, p.grid.cell_center(1, 2)),
                         {(0, 0), (0, 1), (1, 1), (1, 2)})


class CampaignUnitTests(TerrainFixture):
    def load_units(self):
        from warno_ag.terrain_units import CampaignUnits
        self.campaign = self.folder.parent / 'campaign'
        self.campaign.mkdir()
        self.documents = {
            'deployments.yaml': {'schema': 1, 'deployments': [
                {'id': 'first', 'battalion': 'first_battalion', 'side': 'nato',
                 'position': list(self.project.grid.cell_center(0, 0)), 'fatigue': 2},
                {'id': 'second', 'side': 'pact', 'position': [-1, -1]}]},
            'aviation.yaml': {'schema': 1, 'airfields': [
                {'id': 'base', 'side': 'nato', 'name': {'en': 'Base', 'ru': 'NA'},
                 'position': list(self.project.grid.cell_center(1, 2))}], 'wings': [
                     {'battalion': 'fighter', 'airfield': 'base', 'available': {'turn': 1}},
                     {'battalion': 'bomber', 'airfield': 'base', 'available': {'turn': 2}}]}}
        for filename, document in self.documents.items():
            (self.campaign / filename).write_text(yaml.safe_dump(document), encoding='utf-8')
        units = CampaignUnits(self.campaign)
        self.project.campaign_units = units
        return units

    def test_classification_updates_for_bounds_water_and_overlap(self):
        units = self.load_units()
        self.project.apply('strategic_grid', [(0, 0), (1, 2)], terrain='StrategicWater')
        placements = units.placements(self.project)
        self.assertEqual(placements[('army', 'first')]['reasons'], ['On water'])
        self.assertEqual(placements[('army', 'second')]['reasons'], ['Out of bounds'])
        self.assertEqual(placements[('aviation', 'base')]['reasons'], [])
        self.assertEqual(units.assigned_wings('base'), ['fighter', 'bomber'])
        units.units[('army', 'second')]['position'] = units.units[('army', 'first')]['position'][:]
        placements = units.placements(self.project)
        self.assertIn('Overlaps another unit', placements[('army', 'first')]['reasons'])
        self.assertIn('Overlaps another unit', placements[('army', 'second')]['reasons'])
        self.project.apply('strategic_grid', [(0, 0)], terrain='StrategicPlain')
        units.move(('army', 'second'), (1, 1), self.project)
        self.assertTrue(all(not row['reasons'] for row in units.placements(self.project).values()))

    def test_moves_validate_and_only_stage_position_changes(self):
        units = self.load_units()
        before = {name: (self.campaign / name).read_bytes() for name in self.documents}
        self.assertFalse(units.dirty)
        self.assertTrue(units.move(('army', 'second'), (1, 1), self.project))
        self.assertTrue(units.dirty)
        self.assertEqual(units.units[('army', 'second')]['position'], list(self.project.grid.cell_center(1, 1)))
        self.project.apply('strategic_grid', [(0, 2)], terrain='StrategicWater')
        with self.assertRaisesRegex(ValueError, 'water'):
            units.move(('army', 'second'), (0, 2), self.project)
        with self.assertRaisesRegex(ValueError, 'occupies'):
            units.move(('army', 'second'), (0, 0), self.project)
        self.assertTrue(units.move(('aviation', 'base'), (0, 2), self.project))
        staged = units.export_documents(self.campaign, before)
        self.assertEqual(staged['deployments.yaml']['deployments'][0], self.documents['deployments.yaml']['deployments'][0])
        self.assertEqual(staged['aviation.yaml']['wings'], self.documents['aviation.yaml']['wings'])
        for name, raw in before.items():
            self.assertEqual((self.campaign / name).read_bytes(), raw)
        with self.assertRaisesRegex(ValueError, 'loaded campaign'):
            units.export_documents(self.folder, before)
        with self.assertRaisesRegex(ValueError, 'changed since'):
            units.export_documents(self.campaign, {**before, 'deployments.yaml': b'changed'})

    def test_accepting_export_preserves_later_unsaved_moves(self):
        units = self.load_units()
        units.move(('army', 'second'), (1, 1), self.project)
        snapshot = copy.deepcopy(units)
        units.move(('army', 'second'), (0, 1), self.project)
        units.accept_export(snapshot, {'deployments.yaml': b'saved snapshot'})
        self.assertTrue(units.dirty)
        self.assertEqual(units.originals['deployments.yaml'], b'saved snapshot')
        self.assertEqual(units.units[('army', 'second')]['position'], list(self.project.grid.cell_center(0, 1)))

    def test_marker_backgrounds_and_unit_colors(self):
        from PIL import Image
        from warno_ag.terrain_editor import render_map
        units = self.load_units()
        self.project.apply('flags', [(0, 1)], side='pact')
        self.project.apply('labels', [(0, 1)], text='Town')
        rendered = render_map(self.project, Image.new('RGB', (300, 200), 'black'),
                              ['army', 'airfields', 'flags', 'labels'], (300, 200))
        for box, color in [((100, 75, 125, 100), (255, 255, 255)),
                           ((175, 75, 200, 100), (255, 255, 255)),
                           ((25, 0, 75, 25), (57, 123, 232)),
                           ((225, 175, 275, 200), (57, 123, 232))]:
            self.assertIn(color, rendered.crop(box).getdata())
        self.assertEqual(units.units[('aviation', 'base')]['name']['ru'], 'NA')


@unittest.skipUnless(os.name == 'nt' or os.environ.get('DISPLAY'), 'Desktop Tk display required')
class TerrainEditorDesktopTests(TerrainFixture):
    def setUp(self):
        super().setUp()
        import tkinter as tk
        from PIL import Image
        from warno_ag.terrain_editor import TerrainEditor
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        Image.new('RGB', (300, 200), '#aaaaaa').save(self.folder / 'surface/surface.png')
        Image.new('I;16', (8, 8)).save(self.folder / 'heightmap/heightmap.png')
        self.app = TerrainEditor(self.root)
        self.app.open_folder(self.folder)
        self.app.set_zoom(1)

    def event(self, row, column, ctrl=False):
        x = (column + 0.5) * self.app.display_size[0] / 3
        y = (row + 0.5) * self.app.display_size[1] / 2
        return SimpleNamespace(x=x, y=y, state=4 if ctrl else 0)

    def click(self, row, column, ctrl=False):
        self.app.click(self.event(row, column, ctrl))

    def switch(self, layer):
        self.app.layer.set(layer)
        self.app.switch_layer()

    def load_campaign(self):
        CampaignUnitTests.load_units(self)
        self.app.load_campaign(self.campaign)
        return self.app.project.campaign_units

    def select_placement(self, kind, key):
        app = self.app
        index = app.unit_list_rows[kind].index(key)
        app.unit_lists[kind].selection_clear(0, 'end')
        app.unit_lists[kind].selection_set(index)
        app.select_unit(kind)

    def test_placement_lists_follow_army_aviation_and_airfield_layers(self):
        self.load_campaign()
        for layer, expected in (('army', 'army'), ('aviation', 'aviation'), ('airfields', 'aviation')):
            with self.subTest(layer=layer):
                self.switch(layer)
                rows = self.app.unit_list_rows
                self.assertTrue(rows['valid'] or rows['invalid'])
                self.assertTrue(all(key[0] == expected for values in rows.values() for key in values))
        self.switch('flags')
        self.assertEqual({key[0] for values in self.app.unit_list_rows.values() for key in values},
                         {'army', 'aviation'})

    def test_flag_name_is_editable_and_pending_name_updates_influence(self):
        app = self.app
        self.switch('flags')
        self.click(0, 0)
        app.side.set('pact')
        app.text.set('Named Objective')
        self.assertTrue(app.apply_form())
        self.click(0, 1)
        self.click(0, 0)
        self.assertEqual(app.text.get(), 'Named Objective')
        app.text.set('Renamed Objective')
        self.switch('influence')
        self.assertEqual(app.side.get(), 'pact')
        self.assertEqual(app.project.entries_at('flags', (0, 0))[0]['name'],
                         {'en': 'Renamed Objective', 'ru': 'NA'})

    def test_objective_dialog_defaults_validation_and_result(self):
        from warno_ag.terrain_editor import CampaignObjectivesDialog
        campaign = {'turns': 24, 'score_to_win': 200, 'victory': {
            'time_limit': 'nato', 'pact_capture': 'blue', 'nato_capture': 'red'}}
        map_data = {'flags': [
            {'id': 'blue', 'name': {'en': 'Same name'}, 'initial_owner': 'nato'},
            {'id': 'red', 'name': {'en': 'Same name'}, 'initial_owner': 'pact'},
            {'id': 'neutral', 'name': {'en': 'Neutral'}, 'initial_owner': None}]}
        with patch.object(CampaignObjectivesDialog, 'wait_window'):
            dialog = CampaignObjectivesDialog(self.root, campaign, map_data)
        try:
            self.assertEqual(dialog.defender.get(), 'nato')
            self.assertEqual(dialog.targets['pact'].get(), 'Same name [blue]')
            self.assertEqual(dialog.targets['nato'].get(), 'Same name [red]')
            self.assertNotIn('neutral', dialog.target_choices['nato'].values())
            dialog.turns.set('1')
            with patch('warno_ag.terrain_editor.messagebox.showerror') as error:
                self.assertFalse(dialog.validate())
            error.assert_called_once()
            dialog.turns.set('30')
            dialog.defender.set('pact')
            self.assertTrue(dialog.validate())
            dialog.apply()
            self.assertEqual(dialog.result, {'defender': 'pact', 'pact_capture': 'blue',
                'nato_capture': 'red', 'turns': 30, 'score_to_win': 200})
        finally:
            dialog.destroy()

    def test_cancelled_objectives_do_not_start_export(self):
        with patch.object(self.app, 'prompt_campaign_objectives', return_value=None) as prompt, \
                patch.object(self.app, '_start_export') as export:
            self.app.export_to_campaign(self.folder)
        prompt.assert_called_once_with(self.folder)
        export.assert_not_called()
        self.assertFalse(self.app.busy)

    def test_loaded_campaign_lists_moves_and_shows_assigned_wings(self):
        app = self.app
        units = self.load_campaign()
        self.assertEqual(app.unit_list_rows['invalid'], [('army', 'second')])
        self.assertEqual(set(app.unit_list_rows['valid']), {('army', 'first'), ('aviation', 'base')})
        self.select_placement('invalid', ('army', 'second'))
        self.assertEqual(app.active_layer, 'army')
        self.click(1, 1)
        self.assertEqual(units.units[('army', 'second')]['position'], list(app.project.grid.cell_center(1, 1)))
        self.assertEqual(app.unit_list_rows['invalid'], [])
        self.assertTrue(app.dirty)
        self.switch('aviation')
        with patch.object(app, 'center_cell') as center:
            self.select_placement('valid', ('aviation', 'base'))
        center.assert_called_once_with((1, 2))
        self.assertEqual(app.active_layer, 'aviation')
        self.assertIn('fighter', app.unit_text.get())
        self.assertIn('bomber', app.unit_text.get())
        self.assertIn('Assigned wings', app.unit_text.get())
        self.switch('airfields')
        self.assertEqual(app.selected_unit, ('aviation', 'base'))
        self.click(0, 2)
        self.assertEqual(units.units[('aviation', 'base')]['position'], list(app.project.grid.cell_center(0, 2)))
        self.assertEqual(units.assigned_wings('base'), ['fighter', 'bomber'])
        self.switch('strategic_grid')
        self.click(1, 1)
        app.terrain.set('StrategicWater')
        app.apply_form()
        self.assertEqual(app.unit_list_rows['invalid'], [('army', 'second')])
        self.assertIn('On water', app.unit_lists['invalid'].get(0))

    def test_map_click_selects_airbase_and_airfield_view_shares_its_position(self):
        app = self.app
        units = self.load_campaign()
        units.units[('aviation', 'base')]['position'][0] += 10
        original = units.units[('aviation', 'base')]['position'][:]
        self.switch('airfields')
        self.click(1, 2)
        self.assertEqual(app.selected_unit, ('aviation', 'base'))
        self.assertIn('fighter', app.unit_text.get())
        self.assertFalse(app.dirty)
        self.click(1, 2)
        self.assertEqual(units.units[('aviation', 'base')]['position'], original)
        self.assertFalse(app.dirty)
        self.click(0, 1)
        self.assertTrue(app.dirty)
        self.assertEqual(app.project.campaign_units.units[('aviation', 'base')]['position'],
                         list(app.project.grid.cell_center(0, 1)))
        self.assertIn('fighter', app.unit_text.get())

    def test_regular_terrain_export_keeps_unit_moves_unsaved(self):
        app = self.app
        self.load_campaign()
        self.select_placement('invalid', ('army', 'second'))
        self.click(1, 1)
        before = (self.campaign / 'deployments.yaml').read_bytes()
        with patch('warno_ag.terrain_editor.messagebox.showinfo'):
            app.export()
            deadline = time.monotonic() + 10
            while app.busy and time.monotonic() < deadline:
                self.root.update()
                time.sleep(.01)
        self.assertFalse(app.busy)
        self.assertTrue(app.dirty)
        self.assertTrue(app.project.campaign_units.dirty)
        self.assertEqual((self.campaign / 'deployments.yaml').read_bytes(), before)

    def test_campaign_export_targets_loaded_folder_and_preserves_later_moves(self):
        from warno_ag.terrain_campaign import _yaml
        app = self.app
        units = self.load_campaign()
        self.select_placement('invalid', ('army', 'second'))
        self.click(1, 1)
        started, finish = threading.Event(), threading.Event()
        expected = {'placement_review': [], 'scenery_objects': 0, 'backup_directory': None}

        def export(snapshot, folder, objectives=None):
            self.assertEqual(folder, self.campaign.resolve())
            started.set()
            if not finish.wait(5):
                raise TimeoutError('Test did not release the export worker')
            saved = snapshot.campaign_units
            written = {name: _yaml(document) for name, document in saved.documents.items()}
            saved.accept_export(saved, written)
            return expected

        with patch.object(TerrainProject, 'export_to_campaign', autospec=True, side_effect=export), \
                patch.object(app, 'prompt_campaign_objectives', return_value={'test': 'settings'}), \
                patch('warno_ag.terrain_editor.filedialog.askdirectory') as dialog, \
                patch('warno_ag.terrain_editor.messagebox.showinfo'):
            app.export_to_campaign()
            self.assertTrue(started.wait(5))
            self.click(0, 1)
            finish.set()
            deadline = time.monotonic() + 10
            while app.busy and time.monotonic() < deadline:
                self.root.update()
                time.sleep(.01)
            self.assertFalse(app.busy)
            self.assertTrue(app.dirty)
            self.assertTrue(units.dirty)
            self.assertEqual(units.saved_positions[('army', 'second')], list(app.project.grid.cell_center(1, 1)))
            self.assertEqual(units.units[('army', 'second')]['position'], list(app.project.grid.cell_center(0, 1)))
            app.export_to_campaign()
            deadline = time.monotonic() + 10
            while app.busy and time.monotonic() < deadline:
                self.root.update()
                time.sleep(.01)
            self.assertFalse(app.busy)
            self.assertFalse(app.dirty)
            self.assertFalse(units.dirty)
        dialog.assert_not_called()

    def test_desktop_selection_pending_edits_and_background_export(self):
        app = self.app
        self.switch('strategic_grid')
        self.click(0, 0)
        self.click(1, 2, ctrl=True)
        self.assertEqual(app.selection, {(0, 0), (1, 2)})
        app.terrain.set('StrategicUrban')
        app.apply_form()
        self.switch('road')
        app.set_road(True)
        self.assertTrue(app.project.cells[(1, 2)]['road'])
        self.click(1, 1)
        self.assertEqual(app.selection, {(1, 1)})
        self.switch('labels')
        app.text.set('Northern Town')
        self.click(0, 0)  # Pending label on previous cell is committed before moving.
        self.assertEqual(app.project.entries_at('labels', (1, 1))[0]['text']['en'], 'Northern Town')
        self.switch('waypoints')
        self.click(1, 0)
        app.text.set('route_start')
        with patch('warno_ag.terrain_editor.messagebox.showinfo'):
            app.export()
            deadline = time.monotonic() + 10
            while app.busy and time.monotonic() < deadline:
                self.root.update()
                time.sleep(0.01)
        self.assertFalse(app.busy)
        reopened = TerrainProject.open(self.folder)
        self.assertEqual(reopened.entries_at('waypoints', (1, 0))[0]['id'], 'route_start')
        self.assertEqual(len(yaml.safe_load((self.folder / 'world.yaml').read_text())['objects']), 18)

    def test_ctrl_click_toggles_cells_on_every_layer(self):
        from warno_ag.terrain_project import LAYERS
        for layer in LAYERS:
            with self.subTest(layer=layer):
                self.switch(layer)
                self.click(0, 0)
                self.click(0, 2, ctrl=True)
                self.assertEqual(self.app.selection, {(0, 0), (0, 2)})
                self.click(0, 0, ctrl=True)
                self.app.release(self.event(0, 0))
                self.assertEqual(self.app.selection, {(0, 2)})
                self.click(0, 2, ctrl=True)
                self.app.release(self.event(0, 2))
                self.assertEqual(self.app.selection, set())

    def test_ctrl_drag_adds_crossed_cells_until_release(self):
        app = self.app
        self.switch('strategic_grid')
        self.click(1, 0)
        self.click(0, 0, ctrl=True)
        app.drag(self.event(0, 2, ctrl=True))
        self.assertEqual(app.selection, {(1, 0), (0, 0), (0, 1), (0, 2)})
        app.drag(self.event(0, 0, ctrl=True))  # Revisiting cells does not toggle them.
        self.assertEqual(app.selection, {(1, 0), (0, 0), (0, 1), (0, 2)})
        app.release(self.event(1, 0))  # Final segment is included even without another motion event.
        app.drag(self.event(1, 2, ctrl=True))
        self.assertNotIn((1, 2), app.selection)
        self.assertIsNone(app.drag_position)
        app.terrain.set('StrategicForest')
        self.assertTrue(app.apply_form())
        self.assertTrue(all(app.project.cells[cell]['terrain'] == 'StrategicForest' for cell in app.selection))
        self.click(0, 0)
        app.drag(self.event(0, 2))  # Plain dragging does not extend selection.
        self.assertEqual(app.selection, {(0, 0)})
        self.click(0, 0, ctrl=True)
        app.release(self.event(0, 2))  # Dragging from a selected cell includes the starting cell.
        self.assertEqual(app.selection, {(0, 0), (0, 1), (0, 2)})

    def test_pending_edit_failure_blocks_ctrl_drag(self):
        app = self.app
        self.switch('labels')
        self.click(0, 0)
        app.text.set('Invalid!')
        with patch('warno_ag.terrain_editor.messagebox.showerror') as error:
            self.click(0, 2, ctrl=True)
        error.assert_called_once()
        app.drag(self.event(1, 2, ctrl=True))
        self.assertEqual(app.selection, {(0, 0)})
        self.assertTrue(app.form_dirty)

    def test_point_edit_controls_wait_for_one_cell_without_losing_selection(self):
        app = self.app
        self.switch('strategic_grid')
        self.click(0, 0)
        self.click(0, 1, ctrl=True)
        self.switch('labels')
        self.assertEqual(app.selection, {(0, 0), (0, 1)})
        self.assertIn('Select one cell', app.selection_text.get())
        self.assertTrue(all(widget.instate(['disabled'])
                            for widget in app.forms['labels'].winfo_children()))
        self.click(0, 1, ctrl=True)
        self.assertTrue(all(not widget.instate(['disabled'])
                            for widget in app.forms['labels'].winfo_children()))
        app.text.set('Town')
        self.assertTrue(app.apply_form())
        self.assertEqual(app.project.entries_at('labels', (0, 0))[0]['text'], {'en': 'Town', 'ru': 'NA'})

    def test_layer_checkboxes_control_rendering_independently_of_active_layer(self):
        from warno_ag.terrain_editor import EDITOR_LAYERS, render_map
        app = self.app
        self.assertTrue(all(visible.get() for visible in app.layer_visibility.values()))
        self.click(0, 0)
        app.project.apply('flags', [(0, 0)], side='pact')
        with patch('warno_ag.terrain_editor.render_map', wraps=render_map) as render:
            for layer in EDITOR_LAYERS:
                app.layer_visibility[layer].set(False)
            app.redraw()
            self.assertEqual(render.call_args.args[2], set())
            app.layer_visibility['flags'].set(True)
            app.redraw()
            self.assertEqual(render.call_args.args[2], {'flags'})
            self.switch('road')
            self.assertEqual(render.call_args.args[2], {'flags'})
        self.assertEqual(app.selection, {(0, 0)})
        self.assertEqual(app.active_layer, 'road')
        self.assertFalse(app.dirty)

    def test_exported_world_compiles_with_framework_world_authoring(self):
        from warno_ag.stock_scenery import scenery_catalog_from_graph
        from warno_ag.world_authoring import compile_world
        assets = TREES + URBAN_BUILDINGS + SEMIURBAN_BUILDINGS
        graph = {'objects': [
            {'id': number, 'class': 'TSceneryDescriptorModel3D', 'is_top_object': True,
             'properties': [{'property_name': 'RegistrationName', 'value': {'value': asset}}]}
            for number, asset in enumerate(assets)]}
        catalog = scenery_catalog_from_graph(graph, 'Steelman', 'a' * 64)
        p = self.app.project
        for column, terrain in enumerate(('StrategicForest', 'StrategicUrban', 'StrategicSemiUrban')):
            p.apply('strategic_grid', [(0, column)], terrain=terrain)
        paths, count = p.export(random.Random(20))
        compiled, report = compile_world(paths[0], scenery_catalog=catalog)
        self.assertEqual(len(compiled['objects']), count)
        self.assertEqual(count, 21)
        self.assertEqual(report['surface_size'], [300, 200])

    def test_campaign_export_runs_in_background_and_surfaces_placement_review(self):
        app = self.app
        target = self.folder.parent / 'selected_campaign'
        expected = {'map_name': 'GeneratedMap', 'scenery_objects': 9,
                    'backup_directory': '.terrain-export-backups/example',
                    'placement_review': [{'id': 'unit', 'reasons': ['Geographic bounds changed']}]}
        self.switch('labels')
        self.click(0, 0)
        app.text.set('Pending Town')
        app._changed()
        with patch.object(TerrainProject, 'export_to_campaign', return_value=expected) as export, \
                patch.object(app, 'prompt_campaign_objectives', return_value={'test': 'settings'}), \
                patch('warno_ag.terrain_editor.filedialog.askdirectory', return_value=str(target)), \
                patch('warno_ag.terrain_editor.messagebox.showwarning') as warning:
            app.export_to_campaign()
            self.assertTrue(app.busy)
            self.assertEqual(str(app.campaign_button['state']), 'disabled')
            deadline = time.monotonic() + 10
            while app.busy and time.monotonic() < deadline:
                self.root.update()
                time.sleep(.01)
        self.assertFalse(app.busy)
        self.assertFalse(app.dirty)
        export.assert_called_once_with(target, objectives={'test': 'settings'})
        warning.assert_called_once()
        self.assertIn('1 placements need review', app.status.get())
        self.assertEqual(app.project.entries_at('labels', (0, 0))[0]['text']['en'], 'Pending Town')
        self.assertEqual(str(app.campaign_button['state']), 'normal')


if __name__ == '__main__':
    unittest.main()
