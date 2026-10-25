"""Authoring, export safety, overlay isolation and desktop interaction checks."""
import copy
import json
import os
from pathlib import Path
import random
import tempfile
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

    def click(self, row, column, ctrl=False):
        x = (column + 0.5) * self.app.display_size[0] / 3
        y = (row + 0.5) * self.app.display_size[1] / 2
        self.app.click(SimpleNamespace(x=x, y=y, state=4 if ctrl else 0))

    def switch(self, layer):
        self.app.layer.set(layer)
        self.app.switch_layer()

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

    def test_overlay_uses_only_active_layer_and_respects_world_geometry(self):
        from PIL import Image
        from warno_ag.terrain_editor import render_map
        p = self.app.project
        p.apply('flags', [(0, 0)], side='pact')
        background = Image.new('RGB', (300, 200), '#aaaaaa')
        flagged = render_map(p, background, 'flags', (300, 200))
        influence = render_map(p, background, 'influence', (300, 200))
        self.assertGreater(flagged.getpixel((50, 50))[0], flagged.getpixel((50, 50))[2])
        self.assertEqual(influence.getpixel((50, 50)), (170, 170, 170))
        p.apply('labels', [(0, 0)], text='Town')
        self.assertEqual(flagged.tobytes(), render_map(p, background, 'flags', (300, 200)).tobytes())
        data = copy.deepcopy(p.map)
        data['strategic_grid']['bounds'] = [655360, 655360, 1310720, 1310720]
        inset = TerrainProject(self.folder, p.world, data)
        rendered = render_map(inset, background, 'strategic_grid', (300, 200))
        self.assertEqual(rendered.getpixel((50, 50)), (170, 170, 170))
        self.assertNotEqual(rendered.getpixel((175, 125)), (170, 170, 170))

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


if __name__ == '__main__':
    unittest.main()
