"""Terrain editor document model, independent of Tk and image rendering."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import random
import re

import yaml

from .strategic_grid import StrategicGrid
from .strategic_map_contract import validate_map_scale


LAYERS = ('influence', 'flags', 'labels', 'strategic_grid', 'road', 'waypoints')
ENTRY_KEYS = {'influence': 'influence_sources', 'flags': 'flags',
              'labels': 'labels', 'waypoints': 'waypoints'}
TERRAIN_COLORS = {'StrategicWater': '#337ed6', 'StrategicPlain': '#e7ce40',
                  'StrategicForest': '#258238', 'StrategicUrban': '#111111',
                  'StrategicSemiUrban': '#bd7742'}
SIDE_COLORS = {'pact': '#e33e3e', 'nato': '#397be8'}
TREES = ('Steelman_Douglas_01', 'Steelman_Douglas_01_Group',
         'Steelman_Douglas_02', 'Steelman_Douglas_02_Group',
         'Steelman_Hornbeam_Group_01', 'Steelman_Hornbeam_Group_02')
URBAN_BUILDINGS = ('Big_Building_01_A_Steelman', 'Big_Building_01_B_Steelman',
                   'Church_Fulda_Steelman', 'HLM_10_L_Steelman',
                   'HLM_10_Size_2_Steelman', 'HLM_10_V_Steelman',
                   'HLM_15_Size_1_Steelman', 'Office_01_Steelman',
                   'Office_02_Steelman', 'Office_03_A_Steelman',
                   'Supermarket_Industrial_01_Steelman')
SEMIURBAN_BUILDINGS = ('Farm_Animal_01_Steelman', 'Farm_Barn_01_Steelman',
                       'Farm_Habitation_01_Steelman', 'Farm_Habitation_02_Steelman',
                       'Farm_Habitation_03_Steelman', 'Habitation_German_01_A_Steelman',
                       'Habitation_German_04_Steelman')
RENDER_CASE_SIZE = 655360


def _read(path):
    try:
        with Path(path).open(encoding='utf-8-sig') as stream:
            if Path(path).suffix == '.json':
                return json.load(stream)
            return yaml.load(stream, Loader=getattr(yaml, 'CSafeLoader', yaml.SafeLoader))
    except yaml.YAMLError as error:
        raise ValueError(f'Invalid YAML in {path}: {error}') from error


def export_pair(folder, number):
    suffix = f'-{number}' if number else ''
    return tuple(Path(folder) / f'{stem}{suffix}.yaml' for stem in ('world', 'map'))


def latest_pair(folder):
    """Use the largest complete numbered pair, with unsuffixed files as revision 0."""
    numbers = []
    for path in Path(folder).glob('world*.yaml'):
        match = re.fullmatch(r'world(?:-([1-9][0-9]*))?\.yaml', path.name)
        if match:
            number = int(match[1] or 0)
            if all(file.is_file() for file in export_pair(folder, number)):
                numbers.append(number)
    return export_pair(folder, max(numbers)) if numbers else None


class TerrainProject:
    def __init__(self, folder, world, map_data, source_pair=None):
        self.folder = Path(folder).resolve()
        self.world = copy.deepcopy(world)
        self.map = copy.deepcopy(map_data)
        self.source_pair = source_pair
        self.campaign_units = None
        self.grid = StrategicGrid.from_config(self.map['strategic_grid'])
        if self.grid.default_terrain not in TERRAIN_COLORS:
            raise ValueError('Unsupported default terrain')
        if any(cell.terrain not in TERRAIN_COLORS for cell in self.grid.cells):
            raise ValueError('Unsupported terrain type')
        bounds = self.world['bounds']
        if not (bounds[0] <= self.grid.bounds[0] < self.grid.bounds[2] <= bounds[2]
                and bounds[1] <= self.grid.bounds[1] < self.grid.bounds[3] <= bounds[3]):
            raise ValueError('Strategic grid must lie inside world bounds')
        self.map['strategic_grid'] = self.grid.as_dict()
        self.cells = {(cell['row'], cell['column']): cell
                      for cell in self.map['strategic_grid']['cells']}
        self._entries = {}
        for layer, key in ENTRY_KEYS.items():
            self.map.setdefault(key, [])
            if not isinstance(self.map[key], list):
                raise ValueError(f'{key} must be a list')
            self._index(layer)

    @classmethod
    def open(cls, folder):
        folder = Path(folder).resolve()
        if not folder.is_dir():
            raise ValueError('Choose a terrain folder')
        pair = latest_pair(folder)
        if pair:
            world, map_data = (_read(path) for path in pair)
            if world.get('schema') != 'agf-world/v1' or map_data.get('schema') != 1:
                raise ValueError('Unsupported world/map schema')
            project = cls(folder, world, map_data, pair)
        else:
            if (folder / 'world.yaml').exists() or (folder / 'map.yaml').exists():
                raise ValueError('Both world.yaml and map.yaml are needed to reopen an export')
            report_path = folder / 'geodata.json'
            report = _read(report_path) if report_path.is_file() else {}
            if report.get('raster_origin', 'northwest') != 'northwest':
                raise ValueError('New terrain folders must use northwest-origin rasters')
            surface = report.get('surface', 'surface/surface.png')
            heightmap = report.get('heightmap', 'heightmap/heightmap.png')
            cells_path = report.get('strategic_grid_cells', 'surface/strategic-grid-cells.json')
            if not report:
                surface = surface if (folder / surface).is_file() else 'surface.png'
                heightmap = heightmap if (folder / heightmap).is_file() else 'heightmap.png'
                cells_path = cells_path if (folder / cells_path).is_file() else 'strategic-grid-cells.json'
            cells = _read(folder / cells_path)
            if not isinstance(cells, list) or not cells:
                raise ValueError('strategic-grid-cells.json must contain a nonempty list')
            dimensions = (report.get('strategic_grid', {}).get('dimensions')
                          or report.get('render', {}).get('grid_dimensions')
                          or {'width': max(cell['column'] for cell in cells) + 1,
                              'height': max(cell['row'] for cell in cells) + 1})
            identifier = re.sub('[^a-z0-9_]', '_', folder.name.lower())
            if not identifier or not identifier[0].isalpha():
                identifier = 'terrain_' + identifier
            bounds = [0, 0, 2 * RENDER_CASE_SIZE, 2 * RENDER_CASE_SIZE]
            world = {'schema': 'agf-world/v1', 'id': identifier + '_world',
                     'map_name': 'AGF_' + identifier, 'bounds': bounds,
                     'render_cases': {'width': 2, 'height': 2},
                     'raster_axes': 'columns_x_rows_y',
                     'heightmap': {'file': heightmap, 'max_altitude_lbu': 22.3255814},
                     'surface': {'file': surface}, 'objects': []}
            if report.get('dem_source_sha256') and report.get('bounds_wgs84'):
                crop_path = folder / 'heightmap/crop.json'
                crop = _read(crop_path) if crop_path.is_file() else {}
                georeference = {
                    'crs': 'EPSG:4326', 'bounds_wgs84': report['bounds_wgs84'],
                    'elevation_ceiling_m': crop.get('elevation_ceiling_m', 1200),
                    'source_sha256': report['dem_source_sha256'],
                    'raster_origin': 'northwest'}
                if 'scale' in report and report['scale'] is not None:
                    georeference['scale'] = validate_map_scale(report['scale'])
                world['georeference'] = georeference
            project = cls(folder, world, {
                'schema': 1, 'influence_sources': [], 'flags': [], 'labels': [], 'waypoints': [],
                'strategic_grid': {'dimensions': dimensions, 'bounds': bounds,
                                   'default_terrain': 'StrategicPlain', 'cells': cells}})
        if project.world.get('raster_axes') != 'columns_x_rows_y':
            raise ValueError('Only columns_x_rows_y rasters are supported')
        georeference = project.world.get('georeference')
        if isinstance(georeference, dict):
            if georeference.get('raster_origin', 'northwest') != 'northwest':
                raise ValueError('Legacy southwest-origin worlds need migration before editing')
            if 'scale' in georeference:
                validate_map_scale(georeference['scale'])
        project.asset_path(project.world['surface']['file'])
        if 'file' in project.world['heightmap']:
            project.asset_path(project.world['heightmap']['file'])
        return project

    def asset_path(self, relative):
        path = (self.folder / relative).resolve()
        if not path.is_relative_to(self.folder) or not path.is_file():
            raise ValueError(f'Missing asset inside terrain folder: {relative}')
        return path

    def cell_at(self, x, y):
        left, top, right, bottom = self.grid.bounds
        if not (left <= x < right and top <= y < bottom):
            return None
        return (int((y - top) / (bottom - top) * self.grid.height),
                int((x - left) / (right - left) * self.grid.width))

    def _index(self, layer):
        index = {}
        for entry in self.map[ENTRY_KEYS[layer]]:
            index.setdefault(self.cell_at(*entry['position']), []).append(entry)
        self._entries[layer] = index

    def entries_at(self, layer, cell):
        return self._entries[layer].get(cell, [])

    def _replace(self, layer, cell, entry):
        key = ENTRY_KEYS[layer]
        self.map[key] = [row for row in self.map[key]
                         if self.cell_at(*row['position']) != cell]
        if entry is not None:
            self.map[key].append(entry)
        self._index(layer)

    def _used_ids(self, layers):
        return {entry['id'] for layer in layers for entry in self.map[ENTRY_KEYS[layer]]}

    def _new_id(self, base, layers):
        used = self._used_ids(layers)
        candidate, number = base, 1
        while candidate in used:
            candidate = f'{base}_{number}'
            number += 1
        return candidate

    def apply(self, layer, selection, *, side='none', capture_score=20, hold_score=2,
              text='', terrain='StrategicPlain', road=False):
        selection = sorted(set(selection))
        if not selection or any(cell not in self.cells for cell in selection):
            raise ValueError('Select a cell first')
        if layer not in LAYERS:
            raise ValueError('Unknown layer')
        if layer not in ('strategic_grid', 'road') and len(selection) != 1:
            raise ValueError('This layer edits one cell at a time')
        text = text.strip()
        if layer in ('influence', 'flags') and side not in ('pact', 'nato', 'none'):
            raise ValueError('Choose Pact, NATO or None')
        if layer == 'flags' and (type(capture_score) is not int or capture_score < 0
                                 or type(hold_score) is not int or hold_score < 0):
            raise ValueError('Flag scores must be nonnegative integers')
        if layer == 'labels' and any(not (char.isalnum() or char == ' ') for char in text):
            raise ValueError('Labels may contain letters, numbers and spaces')
        if layer == 'waypoints' and text:
            if not re.fullmatch('[a-z][a-z0-9]*(?:_[a-z0-9]+)*', text):
                raise ValueError('Use snake_case: lowercase letters, digits, single underscores')
            current = self.entries_at(layer, selection[0])
            used = self._used_ids(('flags', 'waypoints')) - {row['id'] for row in current}
            if text in used:
                raise ValueError('Waypoint name already belongs to a flag or waypoint')
        if layer == 'strategic_grid' and terrain not in TERRAIN_COLORS:
            raise ValueError('Choose a supported terrain')
        if layer == 'road' and road and any(
                self.cells[cell]['terrain'] == 'StrategicWater' for cell in selection):
            raise ValueError('Roads cannot cross water. Change the terrain first.')
        for cell in selection:
            if layer == 'strategic_grid':
                self.cells[cell]['terrain'] = terrain
                if terrain == 'StrategicWater':
                    self.cells[cell].pop('road', None)
            elif layer == 'road':
                self.cells[cell]['road'] = bool(road)
            else:
                old = self.entries_at(layer, cell)
                entry = copy.deepcopy(old[0]) if old else {}
                if (layer in ('influence', 'flags') and side == 'none'
                        or layer in ('labels', 'waypoints') and not text):
                    self._replace(layer, cell, None)
                    continue
                entry.setdefault('position', list(self.grid.cell_center(*cell)))
                row, column = cell
                if layer == 'influence':
                    entry.update(side=side, value=0.3)
                elif layer == 'flags':
                    entry.setdefault('id', self._new_id(f'flag_r{row}c{column}', ('flags', 'waypoints')))
                    entry.setdefault('name', {'en': f'Flag r{row}c{column}', 'ru': 'NA'})
                    if text:
                        entry['name'] = {'en': text, 'ru': 'NA'}
                    entry.update(initial_owner=side, capture_score=capture_score, hold_score=hold_score)
                    self._replace('influence', cell, {
                        'position': list(entry['position']), 'side': side, 'value': 0.3})
                elif layer == 'labels':
                    entry.setdefault('id', self._new_id(f'label_r{row}c{column}', ('labels',)))
                    entry.setdefault('size', 'medium')
                    entry['text'] = {'en': text, 'ru': 'NA'}
                else:
                    entry['id'] = text
                self._replace(layer, cell, entry)

    def color(self, layer, cell):
        if layer == 'strategic_grid':
            return TERRAIN_COLORS[self.cells[cell]['terrain']]
        if layer == 'road':
            return '#383838' if self.cells[cell].get('road') else None
        entries = self.entries_at(layer, cell)
        if not entries:
            return None
        if layer in ('labels', 'waypoints'):
            return '#383838'
        return SIDE_COLORS.get(entries[0].get('side' if layer == 'influence' else 'initial_owner'))

    def set_render_cases(self, width, height):
        if self.source_pair is not None:
            raise ValueError('Existing world geometry is retained')
        if any(type(value) is not int or not 1 <= value <= 32 for value in (width, height)):
            raise ValueError('Render tile dimensions must be integers from 1 to 32')
        old_bounds = self.world['bounds']
        bounds = [0, 0, width * RENDER_CASE_SIZE, height * RENDER_CASE_SIZE]
        for key in ENTRY_KEYS.values():
            for entry in self.map[key]:
                x, y = entry['position']
                entry['position'] = [x / old_bounds[2] * bounds[2], y / old_bounds[3] * bounds[3]]
        self.world['bounds'] = bounds
        self.world['render_cases'] = {'width': width, 'height': height}
        self.map['strategic_grid']['bounds'] = list(bounds)
        self.grid = StrategicGrid.from_config(self.map['strategic_grid'])
        for layer in ENTRY_KEYS:
            self._index(layer)

    def generate_objects(self, rng=None):
        rng = rng or random.Random()
        objects = []
        for (row, column), cell in sorted(self.cells.items()):
            terrain = cell['terrain']
            if terrain == 'StrategicForest' and not cell.get('road'):
                count, assets = 9, TREES
            elif terrain == 'StrategicUrban':
                count, assets = 9, URBAN_BUILDINGS
            elif terrain == 'StrategicSemiUrban':
                count, assets = 3, SEMIURBAN_BUILDINGS
            else:
                continue
            left, top, right, bottom = self.grid.cell_bounds(row, column)
            for number in range(count):
                # Keep points strictly inside their cell, away from shared boundaries.
                x = left + (right - left) * rng.uniform(0.05, 0.95)
                y = top + (bottom - top) * rng.uniform(0.05, 0.95)
                objects.append({'id': f'scenery_r{row}c{column}_{number}',
                                'asset': rng.choice(assets), 'position': [x, y],
                                'rotation_degrees': rng.uniform(0, 360),
                                'scale': 1.0, 'ground_offset_lbu': 0})
        return objects

    def export(self, rng=None):
        """Serialize before reserving both names; never overwrite either member of a pair."""
        StrategicGrid.from_config(self.map['strategic_grid'])
        world = copy.deepcopy(self.world)
        world['objects'] = self.generate_objects(rng)
        map_data = copy.deepcopy(self.map)
        for entry in map_data['influence_sources']:
            entry['value'] = 0.3
        dumps = getattr(yaml, 'CSafeDumper', yaml.SafeDumper)
        documents = [yaml.dump(document, Dumper=dumps, allow_unicode=True, sort_keys=False)
                     for document in (world, map_data)]
        number = 0
        while True:
            paths = export_pair(self.folder, number)
            if any(path.exists() for path in paths):
                number += 1
                continue
            created, streams = [], []
            try:
                for path in paths:
                    streams.append(path.open('x', encoding='utf-8', newline='\n'))
                    created.append(path)
            except FileExistsError:
                for stream in streams:
                    stream.close()
                for path in created:
                    path.unlink()
                number += 1
                continue
            except OSError:
                for stream in streams:
                    stream.close()
                for path in created:
                    path.unlink()
                raise
            try:
                for stream, document in zip(streams, documents):
                    stream.write(document)
                for stream in streams:
                    stream.close()
            except BaseException:
                for stream in streams:
                    stream.close()
                for path in created:
                    path.unlink()
                raise
            return paths, len(world['objects'])

    def export_to_campaign(self, folder, objectives=None):
        """Update an existing campaign using the current terrain snapshot."""
        from .terrain_campaign import export_to_campaign
        return export_to_campaign(self, folder, objectives=objectives)
