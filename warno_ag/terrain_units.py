"""Campaign placements edited alongside a terrain project."""
from __future__ import annotations

import copy
import math
from pathlib import Path

import yaml

from .storage import safe_child


UNIT_FILES = {'aviation': ('aviation.yaml', 'airfields'),
              'army': ('deployments.yaml', 'deployments')}


class CampaignUnits:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.documents = {}
        self.originals = {}
        self.units = {}
        for layer, (filename, key) in UNIT_FILES.items():
            path = safe_child(self.folder, filename)
            raw = path.read_bytes()
            try:
                document = yaml.safe_load(raw)
            except yaml.YAMLError as error:
                raise ValueError(f'Invalid YAML in {filename}: {error}') from error
            if not isinstance(document, dict) or not isinstance(document.get(key), list):
                raise ValueError(f'{filename} must contain a {key} list')
            self.documents[filename] = document
            self.originals[filename] = raw
            for row in document[key]:
                if not isinstance(row, dict) or not isinstance(row.get('id'), str):
                    raise ValueError(f'Each {key} entry must have an id')
                unit_key = (layer, row['id'])
                if unit_key in self.units:
                    raise ValueError(f'Duplicate {layer} id: {row["id"]}')
                if row.get('side') not in ('nato', 'pact'):
                    raise ValueError(f'{row["id"]} must have a nato or pact side')
                position = row.get('position')
                if (not isinstance(position, list) or len(position) != 2 or
                        any(type(value) not in (int, float) or not math.isfinite(value)
                            for value in position)):
                    raise ValueError(f'{row["id"]} must have two finite position coordinates')
                self.units[unit_key] = row
        self.saved_positions = {key: list(row['position']) for key, row in self.units.items()}

    @property
    def dirty(self):
        return any(row['position'] != self.saved_positions[key] for key, row in self.units.items())

    def placements(self, project):
        occupied = {}
        for key, row in self.units.items():
            cell = project.cell_at(*row['position'])
            if cell is not None:
                occupied.setdefault(cell, []).append(key)
        result = {}
        for key, row in self.units.items():
            cell = project.cell_at(*row['position'])
            reasons = []
            if cell is None:
                reasons.append('Out of bounds')
            else:
                if key[0] == 'army' and project.cells[cell]['terrain'] == 'StrategicWater':
                    reasons.append('On water')
                if len(occupied[cell]) > 1:
                    reasons.append('Overlaps another unit')
            result[key] = {'cell': cell, 'reasons': reasons}
        return result

    def move(self, key, cell, project):
        if cell not in project.cells:
            raise ValueError('Select a cell inside the terrain grid')
        if key[0] == 'army' and project.cells[cell]['terrain'] == 'StrategicWater':
            raise ValueError('Army units cannot be placed on water')
        if any(other != key and project.cell_at(*row['position']) == cell
               for other, row in self.units.items()):
            raise ValueError('Another unit already occupies this cell')
        position = list(project.grid.cell_center(*cell))
        changed = self.units[key]['position'] != position
        self.units[key]['position'] = position
        return changed

    def assigned_wings(self, airfield):
        return [row['battalion'] for row in self.documents['aviation.yaml'].get('wings', [])
                if row.get('airfield') == airfield]

    def export_documents(self, destination, originals):
        if Path(destination).resolve() != self.folder:
            raise ValueError('Export unit positions to the loaded campaign folder')
        for filename, raw in self.originals.items():
            if originals[filename] != raw:
                raise ValueError(f'{filename} changed since the campaign was loaded; reload the campaign')
        # Write only changed files, retaining all non-position fields.
        return {filename: copy.deepcopy(self.documents[filename])
                for layer, (filename, _key) in UNIT_FILES.items()
                if any(row['position'] != self.saved_positions[key]
                       for key, row in self.units.items() if key[0] == layer)}

    def accept_export(self, snapshot, written):
        """Advance saved positions without losing moves made during the export."""
        self.originals.update(written)
        self.saved_positions = {key: list(row['position']) for key, row in snapshot.units.items()}
