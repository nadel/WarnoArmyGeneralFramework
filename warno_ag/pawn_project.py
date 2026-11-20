"""Campaign roster editing without game resources or a desktop display."""
from __future__ import annotations

import copy
import csv
import math
import re
import unicodedata
from pathlib import Path

import yaml

from .authoring import _read_yaml, _validate_initial_state
from .pawn import pawn_action_points
from .storage import safe_child


COUNTRIES = {
    'nato': ('US', 'UK', 'FR', 'RFA', 'BEL', 'NL', 'CAN', 'ESP', 'DK', 'LUX'),
    'pact': ('SOV', 'DDR', 'POL', 'TCH', 'CUB'),
}
FOB_PICKER_NAMES = {'FOB_US': 'FOB/FARP_US', 'FOB_SOV': 'FOB/FARP_SOV'}
ID = re.compile(r'[a-z][a-z0-9_]*\Z')


def display_name(row):
    return row.get('name_text', {}).get('en') or row.get('name', row.get('id', ''))


def set_name(row, name, field='name'):
    if not isinstance(name, str) or not name.strip() or len(name.encode('utf-16-le')) // 2 > 30:
        raise ValueError('Names must contain 1–30 UTF-16 characters.')
    row[field] = name
    row[field + '_text'] = {'en': name, 'ru': 'NA'}


_NUMBERED_NAME = re.compile(r'(?P<number>[1-9][0-9]*)(?P<suffix>st|nd|rd|th)?(?P<gap>\s+)(?P<base>.+)\Z', re.I)
_LETTER_NAME = re.compile(r'(?P<letter>[A-Z])(?P<gap>\s+)(?P<base>.+)\Z')
_LETTER_SIBLING = re.compile(r'(?P<letters>[A-Z]+)\s+(?P<base>.+)\Z')


def _letter_number(letters):
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - ord('A') + 1
    return number


def _number_letters(number):
    letters = ''
    while number:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord('A') + remainder) + letters
    return letters


def first_available_ordinal_name(name, sibling_names):
    """Renumber a leading numeric or letter ordinal among matching sibling names."""
    numbered = _NUMBERED_NAME.fullmatch(name)
    lettered = _LETTER_NAME.fullmatch(name) if numbered is None else None
    if numbered is None and lettered is None:
        return name
    base = (numbered or lettered)['base'].strip().casefold()
    used = set()
    for sibling in sibling_names:
        match = (_NUMBERED_NAME if numbered else _LETTER_SIBLING).fullmatch(sibling)
        if match and match['base'].strip().casefold() == base:
            used.add(int(match['number']) if numbered else _letter_number(match['letters']))
    number = 1
    while number in used:
        number += 1
    match = numbered or lettered
    if numbered:
        if numbered['suffix'] is None:
            prefix = str(number)
        else:
            suffix = 'th' if number % 100 in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th')
            prefix = str(number) + (suffix.upper() if numbered['suffix'].isupper() else suffix)
    else:
        prefix = _number_letters(number)
    return prefix + match['gap'] + match['base']


def unique_id(stem, rows):
    used = {row['id'] for row in rows}
    candidate, number = stem, 2
    while candidate in used:
        candidate = f'{stem}_{number}'
        number += 1
    return candidate


def battalion_id(name):
    """Make an ASCII campaign identifier from the authored battalion name."""
    transliteration = dict(zip('абвгдеёжзийклмнопрстуфхцчшщъыьэюя', (
        'a', 'b', 'v', 'g', 'd', 'e', 'yo', 'zh', 'z', 'i', 'y', 'k', 'l', 'm',
        'n', 'o', 'p', 'r', 's', 't', 'u', 'f', 'kh', 'ts', 'ch', 'sh', 'shch',
        '', 'y', '', 'e', 'yu', 'ya')))
    text = ''.join(transliteration.get(character, character) for character in name.casefold())
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    stem = re.sub('[^a-z0-9]+', '_', text).strip('_') or 'battalion'
    return 'bn_' + stem if stem[0].isdigit() else stem


def _named_ids(pairs):
    """Allocate simultaneously, reserving natural names and existing duplicate suffixes."""
    if len({identifier for identifier, _ in pairs}) != len(pairs):
        raise ValueError('Cannot rename duplicate identifiers; resolve them before saving.')
    groups = {}
    for identifier, stem in pairs:
        groups.setdefault(stem, []).append(identifier)
    result = {stem if stem in members else members[0]: stem for stem, members in groups.items()}
    used = set(result.values())
    for identifier, stem in pairs:
        if identifier in result:
            continue
        suffix = identifier.removeprefix(stem + '_')
        if identifier.startswith(stem + '_') and suffix.isdigit() and int(suffix) >= 2 and identifier not in used:
            candidate = identifier
        else:
            number = 2
            candidate = f'{stem}_{number}'
            while candidate in used:
                number += 1
                candidate = f'{stem}_{number}'
        result[identifier] = candidate
        used.add(candidate)
    return result


def _integer(value, minimum, maximum, label):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'{label} must be an integer from {minimum} to {maximum}.')


class UnitCatalog:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.units = {}
        self.packs = {}
        for filename, required in (
                ('units.csv', {'id', 'name_en', 'category', 'tags'}),
                ('packs.csv', {'id', 'unit', 'transport', 'experience', 'number'})):
            with (self.folder / filename).open(encoding='utf-8-sig', newline='') as stream:
                reader = csv.DictReader(stream)
                if not required <= set(reader.fieldnames or []):
                    raise ValueError(f'{filename} requires columns: {", ".join(sorted(required))}')
                target = self.units if filename == 'units.csv' else self.packs
                for original in reader:
                    row = dict(original)
                    if not row['id'] or row['id'] in target:
                        raise ValueError(f'Duplicate or empty ID in {filename}: {row["id"]}')
                    if filename == 'units.csv':
                        country = row['id'].rsplit('_', 1)[-1]
                        row['nation'] = country
                        row['side'] = next((s for s, codes in COUNTRIES.items() if country in codes), None)
                        row['tags'] = tuple(tag.strip() for tag in row['tags'].split(',') if tag.strip())
                    else:
                        row['transport'] = row['transport'] or None
                        row['experience'], row['number'] = int(row['experience']), int(row['number'])
                    target[row['id']] = row
        if not self.units:
            raise ValueError('The unit catalog is empty.')
        # Stock FOBs are omitted from units.csv. Expose only packs actually
        # present in the verified game catalog; the picker name is an alias.
        self.stock_fob_packs = {}
        self.stock_fob_units = {}
        for identifier, name in FOB_PICKER_NAMES.items():
            choices = {pack['experience']: pack['id'] for pack in self.packs.values()
                       if pack['unit'] == identifier and pack['transport'] is None
                       and pack['number'] == 1
                       and pack['id'] == f'{identifier}_{pack["experience"]}'}
            if not choices:
                continue
            self.stock_fob_packs[identifier] = choices
            nation = identifier.rsplit('_', 1)[-1]
            self.stock_fob_units[identifier] = {
                'id': identifier, 'name_en': name, 'category': 'logistics',
                'tags': ('FOB', 'FARP'), 'nation': nation,
                'side': next(side for side, countries in COUNTRIES.items() if nation in countries),
            }
        self.picker_units = {**self.units, **self.stock_fob_units}
        # packs.csv provides transport classification even when units.csv has no tags.
        self.transports = {p['transport'] for p in self.packs.values() if p['transport']}
        self.transports.update(u['id'] for u in self.units.values()
                               if any('transport' in tag.lower() and tag != 'Unite_transportable'
                                      for tag in u['tags']))

    def requires_transport(self, identifier):
        unit = self.picker_units[identifier]
        return (unit['category'] == 'infantry' or
                unit['category'] == 'vehicle' and
                ('Unite_transportable' in unit['tags'] or
                 {'Crew', 'Infanterie'} <= set(unit['tags'])))

    def nations(self, side):
        return sorted({unit['nation'] for unit in self.picker_units.values() if unit['side'] == side})

    def search(self, side, *, category='', text='', mode=None, nations=None, include_stock_fobs=False):
        words = text.casefold().split()
        source = self.picker_units if include_stock_fobs else self.units
        return sorted((row for row in source.values()
                       if row['side'] == side
                       and (nations is None or row['nation'] in nations)
                       and (mode is None or (row['category'] == 'airplane') == (mode == 'air'))
                       and (not category or row['category'] == category)
                       and all(word in (row['name_en'] + ' ' + row['id']).casefold() for word in words)),
                      key=lambda row: (row['name_en'].casefold(), row['id']))

    def label(self, identifier):
        row = self.picker_units.get(identifier)
        return f'{row["name_en"]} [{identifier}]' if row else f'Unknown [{identifier}]'


class PawnProject:
    def __init__(self, folder, catalog):
        self.folder = Path(folder).resolve()
        self.catalog = catalog
        self.documents, self.originals = {}, {}
        self.clipboard = None
        paths = sorted(self.folder.glob('*.yaml')) + sorted((self.folder / 'battalions').glob('*.yaml'))
        if not (self.folder / 'campaign.yaml').is_file():
            raise ValueError('Choose a campaign folder containing campaign.yaml.')
        for path in paths:
            name = path.relative_to(self.folder).as_posix()
            path = safe_child(self.folder, name)
            self.originals[name] = path.read_bytes()
            if name.startswith('battalions/') or name in (
                    'campaign.yaml', 'packs.yaml', 'aviation.yaml', 'deployments.yaml',
                    'reinforcements.yaml', 'events.yaml', 'production.yaml', 'ai.yaml', 'localization.yaml',
                    'emblems.yaml'):
                self.documents[name] = _read_yaml(path)
        self.force_files = sorted(name for name in self.documents if name.startswith('battalions/'))
        if not self.force_files:
            raise ValueError('Campaign has no battalions/*.yaml files.')
        for name in self.force_files:
            self._document_list(name, 'battalions')
        for name, default in (
                ('packs.yaml', {'schema': 1, 'packs': []}),
                ('deployments.yaml', {'schema': 1, 'deployments': []}),
                ('aviation.yaml', {'schema': 1, 'airfields': [], 'wings': []})):
            if name not in self.documents:
                self.documents[name], self.originals[name] = default, None
        self._document_list('packs.yaml', 'packs')
        self._document_list('deployments.yaml', 'deployments')
        self._document_list('aviation.yaml', 'airfields')
        self._document_list('aviation.yaml', 'wings')
        if 'emblems.yaml' in self.documents:
            seen = set()
            for emblem in self._document_list('emblems.yaml', 'emblems'):
                if (not isinstance(emblem, dict) or set(emblem) != {'token', 'image'}
                        or not isinstance(emblem['token'], str)
                        or not emblem['token'].strip()
                        or emblem['token'] in seen or not isinstance(emblem['image'], str)):
                    raise ValueError('emblems.yaml requires unique nonempty emblem tokens and image paths.')
                seen.add(emblem['token'])
        if 'localization.yaml' not in self.documents:
            self.documents['localization.yaml'] = {
                'schema': 1, 'source_language': 'en',
                'translations': {language: {} for language in ('fr', 'de', 'es', 'pl', 'zh')}}
            self.originals['localization.yaml'] = None
        self.saved = copy.deepcopy(self.documents)
        self.validate()

    def _document_list(self, name, key):
        doc = self.documents[name]
        if doc.get('schema') != 1 or not isinstance(doc.get(key), list):
            raise ValueError(f'{name} requires schema: 1 and a {key} list.')
        return doc[key]

    @property
    def battalions(self):
        return [row for name in self.force_files for row in self.documents[name]['battalions']]

    @property
    def aviation(self):
        return self.documents['aviation.yaml']

    @property
    def emblem_tokens(self):
        return tuple(row['token'] for row in self.documents.get('emblems.yaml', {}).get('emblems', []))

    @property
    def packs(self):
        return {**self.catalog.packs, **{row['id']: row for row in self.documents['packs.yaml']['packs']}}

    @property
    def dirty(self):
        return self.documents != self.saved

    @property
    def transports(self):
        return self.catalog.transports | {pack['transport'] for pack in self.documents['packs.yaml']['packs']
                                          if pack.get('transport')}

    @property
    def used_units(self):
        """Tactical units and transports referenced by the current campaign rosters."""
        packs = self.packs
        identifiers = set()
        for battalion in self.battalions:
            for company in battalion['definition']['companies']:
                for platoon in company['platoons']:
                    for entry in platoon['units']:
                        pack = packs[entry['type']]
                        identifiers.add(pack['unit'])
                        if pack['transport']:
                            identifiers.add(pack['transport'])
        return identifiers

    def node(self, path):
        row = self.battalions[path[0]]
        if len(path) > 1:
            row = row['definition']['companies'][path[1]]
        if len(path) > 2:
            row = row['platoons'][path[2]]
        return row

    def children(self, path):
        if not path:
            return self.documents[self.force_files[0]]['battalions']
        return self.node(path)['definition']['companies'] if len(path) == 1 else self.node(path)['platoons']

    def move(self, path, target, after=False):
        """Move one formation or roster entry beside a peer, preserving its data."""
        if len(path) != len(target) or len(path) not in (1, 2, 3, 4):
            raise ValueError('Drag a row onto another row at the same level.')
        if len(path) == 1:
            source = self.node(path)
            destination = self.node(target)
            if (source['side'], self.mode(source)) != (destination['side'], self.mode(destination)):
                raise ValueError('Move battalions within the same coalition and Army/Air view.')
            source_rows = next(self.documents[name]['battalions'] for name in self.force_files
                               if any(row is source for row in self.documents[name]['battalions']))
            target_rows = next(self.documents[name]['battalions'] for name in self.force_files
                               if any(row is destination for row in self.documents[name]['battalions']))
        else:
            if path[:-1] != target[:-1]:
                raise ValueError('Move rows within their current parent.')
            parent = path[:-1]
            source_rows = target_rows = (self.node(parent)['units'] if len(path) == 4
                                         else self.children(parent))
            source, destination = source_rows[path[-1]], target_rows[target[-1]]
        if source is destination:
            return path
        source_rows.pop(next(index for index, row in enumerate(source_rows) if row is source))
        destination_index = next(index for index, row in enumerate(target_rows) if row is destination)
        target_rows.insert(destination_index + int(after), source)
        if len(path) == 1:
            return (next(index for index, row in enumerate(self.battalions) if row is source),)
        return (*path[:-1], next(index for index, row in enumerate(target_rows) if row is source))

    def mode(self, battalion):
        return 'air' if battalion['definition'].get('strategic', {}).get('type') == 'airplane' else 'army'

    def wing(self, battalion):
        return next((row for row in self.aviation['wings'] if row['battalion'] == battalion['id']), None)

    def add(self, parent, side, mode, name):
        if parent:
            battalion = self.node(parent[:1])
            if (battalion['side'], self.mode(battalion)) != (side, mode):
                raise ValueError('Choose a parent in the current coalition and Air/Army view.')
        rows = self.children(parent)
        row = {'id': unique_id(('battalion', 'company', 'platoon')[len(parent)],
                               self.battalions if not parent else rows)}
        if not parent:
            row['id'] = unique_id(battalion_id(name), self.battalions)
            row['side'] = side
            row['definition'] = {'country': COUNTRIES[side][0], 'companies': [],
                                 'map_model_auto': True,
                                 'strategic': {'type': 'airplane' if mode == 'air' else 'mechanized',
                                               'battle_role': 'air_support' if mode == 'air' else 'fighter'}}
            set_name(row['definition'], name)
            set_name(row['definition'], 'New organization', 'organization')
            choices = self.catalog.search(side, mode=mode)
            if choices:
                row['definition']['strategic']['visual'] = {'unit': choices[0]['id']}
            if mode == 'air':
                row['definition']['strategic']['aircraft_role'] = 'fighter'
            self._bind_new_wing(row)
        else:
            row.update(hq=False, **{'platoons' if len(parent) == 1 else 'units': []})
            set_name(row, name)
        rows.append(row)
        return row

    def _bind_new_wing(self, row, source=None):
        if self.mode(row) != 'air':
            return
        fields = [field for field in self.aviation['airfields'] if field['side'] == row['side']]
        wing = copy.deepcopy(source) if source else {'airfield': fields[0]['id'] if fields else '',
                                                   'available': {'turn': 1}}
        wing['battalion'] = row['id']
        self.aviation['wings'].append(wing)

    def copy(self, path):
        self.copy_many((path,))

    def copy_many(self, paths):
        paths = tuple(paths)
        if not paths or len({len(path) for path in paths}) != 1:
            raise ValueError('Copy pawns at one hierarchy level.')
        battalion = self.node(paths[0][:1])
        side, mode = battalion['side'], self.mode(battalion)
        if any((self.node(path[:1])['side'], self.mode(self.node(path[:1]))) != (side, mode)
               for path in paths):
            raise ValueError('Copy pawns in one coalition and Air/Army view.')
        rows = [{'row': copy.deepcopy(self.node(path)),
                 'wing': copy.deepcopy(self.wing(self.node(path[:1]))) if len(path) == 1 else None}
                for path in paths]
        self.clipboard = {'depth': len(paths[0]), 'side': side, 'mode': mode, 'rows': rows,
                          'row': rows[0]['row'], 'wing': rows[0]['wing']}

    def paste(self, parent, side, mode):
        return self.paste_many((parent,), side, mode)[0][1]

    def paste_many(self, parents, side, mode):
        clip = self.clipboard
        parents = tuple(dict.fromkeys(tuple(parent) for parent in parents))
        if not clip or not parents or any(clip['depth'] != len(parent) + 1 for parent in parents):
            raise ValueError('Select a destination parent for the copied battalion, company or platoon.')
        if (side, mode) != (clip['side'], clip['mode']):
            raise ValueError('Paste within the same coalition and Air/Army view.')
        for parent in parents:
            if not parent:
                continue
            battalion = self.node(parent[:1])
            if (battalion['side'], self.mode(battalion)) != (side, mode):
                raise ValueError('Choose a parent in the current coalition and Air/Army view.')
        added = []
        for parent in parents:
            rows = self.children(parent)
            for item in clip['rows']:
                row = copy.deepcopy(item['row'])
                named_row = row['definition'] if not parent else row
                sibling_rows = ([b['definition'] for b in self.battalions
                                 if b['side'] == side and self.mode(b) == mode] if not parent else rows)
                name = first_available_ordinal_name(display_name(named_row),
                                                    (display_name(sibling) for sibling in sibling_rows))
                if name != display_name(named_row):
                    set_name(named_row, name)
                stem = battalion_id(row['definition']['name']) if not parent else row['id']
                row['id'] = unique_id(stem, self.battalions if not parent else rows)
                rows.append(row)
                if not parent:
                    self._bind_new_wing(row, item['wing'])
                added.append((parent, row))
        return added

    def deletion_info(self, path):
        if len(path) != 1:
            return [], []
        identifier = self.node(path)['id']
        removable, blocked = [], []
        for name, doc in self.documents.items():
            if name.startswith('battalions/') or name in ('packs.yaml', 'aviation.yaml'):
                continue
            def visit(value, location):
                if isinstance(value, dict):
                    if (value.get('battalion') == identifier or value.get('spawn') == identifier or
                            identifier in value.get('battalions', []) or
                            identifier in value.get('member_ai', {})):
                        (removable if name in ('deployments.yaml', 'reinforcements.yaml') else blocked).append(location)
                    for key, child in value.items():
                        visit(child, f'{location}.{key}')
                elif isinstance(value, list):
                    for index, child in enumerate(value):
                        visit(child, f'{location}[{index}]')
            visit(doc, name)
        return removable, blocked

    def remove(self, path):
        row = self.node(path)
        if len(path) == 1:
            _, blocked = self.deletion_info(path)
            if blocked:
                raise ValueError('Remove campaign references first: ' + ', '.join(blocked))
            identifier, arrival_ids = row['id'], set()
            for name, key in (('deployments.yaml', 'deployments'), ('reinforcements.yaml', 'reinforcements')):
                if name in self.documents:
                    entries = self.documents[name][key]
                    arrival_ids.update(entry['id'] for entry in entries if entry.get('battalion') == identifier)
                    entries[:] = [entry for entry in entries if entry.get('battalion') != identifier]
            if 'ai.yaml' in self.documents:
                orders = self.documents['ai.yaml']['orders']
                orders[:] = [entry for entry in orders if entry.get('unit') not in arrival_ids]
            self.aviation['wings'][:] = [w for w in self.aviation['wings'] if w['battalion'] != identifier]
            for name in self.force_files:
                rows = self.documents[name]['battalions']
                if any(item is row for item in rows):
                    rows.remove(row)
                    break
        else:
            self.children(path[:-1]).remove(row)

    def _prepared_unit(self, path, unit, transport, experience, number, count, new_packs):
        if len(path) != 3:
            raise ValueError('Select a platoon to edit units.')
        battalion = self.node(path[:1])
        if unit in self.catalog.stock_fob_packs and self.mode(battalion) == 'air':
            raise ValueError('FOBs can only be added to army battalions.')
        self._check_unit(unit, battalion['side'], self.mode(battalion), include_stock_fobs=True)
        if self.catalog.requires_transport(unit):
            if not transport:
                raise ValueError(f'{self.catalog.label(unit)} requires a transport.')
            self._check_unit(transport, battalion['side'], 'army')
            if self.mode(battalion) == 'air' or transport not in self.transports:
                raise ValueError('Choose a catalog transport; aircraft cannot have transports.')
        else:
            transport = None
        _integer(experience, 0, 3, 'Experience')
        _integer(number, 1, 10, 'Units per pack')
        _integer(count, 1, 100, 'Pack count')
        signature = dict(unit=unit, transport=transport or None, experience=experience, number=number)
        available = {**self.packs, **{row['id']: row for row in new_packs}}
        if unit in self.catalog.stock_fob_packs:
            pack_id = self.catalog.stock_fob_packs[unit].get(experience) if number == 1 else None
            if pack_id is None:
                raise ValueError(f'{self.catalog.label(unit)} requires an available stock FOB pack.')
        else:
            pack_id = next((key for key, value in available.items()
                            if all(value[k] == v for k, v in signature.items())), None)
            if pack_id is None:
                pack_id = unique_id('pawn_' + unit.lower(), list(available.values()))
                new_packs.append({'id': pack_id, **signature})
        return {'type': pack_id, 'count': count}

    def set_unit(self, path, unit, transport=None, experience=1, number=1, count=1, index=None):
        new_packs = []
        entry = self._prepared_unit(path, unit, transport, experience, number, count, new_packs)
        entries = self.node(path)['units']
        if index is not None and not 0 <= index < len(entries):
            raise ValueError('Select an existing roster unit to update.')
        self.documents['packs.yaml']['packs'].extend(new_packs)
        if index is None:
            entries.append(entry)
        else:
            entries[index] = entry

    def add_units(self, paths, unit, transport=None, experience=1, number=1, count=1):
        paths = tuple(paths)
        if not paths:
            raise ValueError('Select a platoon first.')
        new_packs = []
        entries = [(path, self._prepared_unit(path, unit, transport, experience, number, count, new_packs))
                   for path in paths]
        self.documents['packs.yaml']['packs'].extend(new_packs)
        for path, entry in entries:
            self.node(path)['units'].append(entry)

    def update_units(self, path, indices, field, value):
        if len(path) != 3:
            raise ValueError('Select a platoon to edit units.')
        rows = self.node(path)['units']
        indices = tuple(dict.fromkeys(indices))
        if not indices or any(type(index) is not int or not 0 <= index < len(rows) for index in indices):
            raise ValueError('Select roster units to update.')
        if field not in ('all', 'type', 'experience', 'count', 'transport'):
            raise ValueError('Choose a roster field to update.')
        if field == 'count':
            _integer(value, 1, 100, 'Pack count')
            for index in indices:
                rows[index]['count'] = value
            return
        new_packs, updates = [], []
        for index in indices:
            old = rows[index]
            pack = self.packs[old['type']]
            unit, transport = pack['unit'], pack['transport']
            experience, number, count = pack['experience'], pack['number'], old['count']
            if field == 'all':
                unit, transport = value['unit'], value['transport']
                experience, number, count = value['experience'], 1, value['count']
            elif field == 'type':
                unit = value
            elif field == 'experience':
                experience = value
            elif field == 'transport':
                if not self.catalog.requires_transport(unit):
                    raise ValueError(f'{self.catalog.label(unit)} does not use a transport.')
                transport = value
            prepared = self._prepared_unit(path, unit, transport, experience, number, count, new_packs)
            updates.append((index, prepared if field == 'all' else {**old, **prepared}))
        self.documents['packs.yaml']['packs'].extend(new_packs)
        for index, entry in updates:
            rows[index] = entry

    def _check_unit(self, identifier, side, mode, *, include_stock_fobs=False):
        source = self.catalog.picker_units if include_stock_fobs else self.catalog.units
        unit = source.get(identifier)
        if not unit or unit['side'] != side:
            raise ValueError(f'Unit {identifier} is missing from the selected {side.upper()} catalog.')

    def validate(self, complete=False):
        from .localisation import campaign_text
        from .pawn import STRATEGIC_ICONS, VISUALS

        def name_fields(row, field='name'):
            text = row.get(field)
            if not isinstance(text, str) or not text.strip() or len(text.encode('utf-16-le')) // 2 > 30:
                raise ValueError(f'{field} must contain 1–30 UTF-16 characters.')
            localized = row.get(field + '_text')
            if localized is not None:
                text = campaign_text(localized, field + '_text')['en']
                if len(text.encode('utf-16-le')) // 2 > 30:
                    raise ValueError('English names must contain 1–30 UTF-16 characters.')

        def identifiers(rows, where):
            seen = set()
            if not isinstance(rows, list):
                raise ValueError(f'{where} must be a list.')
            for row in rows:
                identifier = row.get('id') if isinstance(row, dict) else None
                if not isinstance(identifier, str) or not ID.fullmatch(identifier) or identifier in seen:
                    raise ValueError(f'Invalid or duplicate ID in {where}: {identifier}')
                seen.add(identifier)
        identifiers(self.battalions, 'battalions')
        custom_ids = set()
        for pack in self.documents['packs.yaml']['packs']:
            if pack['id'] in self.catalog.packs or pack['id'] in custom_ids:
                raise ValueError('Duplicate pack: ' + pack['id'])
            custom_ids.add(pack['id'])
        packs = self.packs
        for battalion in self.battalions:
            side, definition = battalion['side'], battalion['definition']
            if side not in COUNTRIES:
                raise ValueError('Battalion side must be nato or pact.')
            if 'companies' not in definition:
                raise ValueError('Legacy catalog-only battalions must be expanded before editing.')
            name_fields(definition)
            name_fields(definition, 'organization')
            country = definition.get('country')
            if country is not None and country not in COUNTRIES[side] and not (country == 'RDA' and side == 'pact'):
                raise ValueError('Battalion country must belong to its coalition.')
            strategy = definition.get('strategic', {})
            if 'initial_state' in definition:
                _validate_initial_state(definition['initial_state'], battalion['id'] + '.initial_state')
            if 'map_model_auto' in definition and type(definition['map_model_auto']) is not bool:
                raise ValueError('map_model_auto must be true or false.')
            kind, role = strategy.get('type'), strategy.get('battle_role')
            if kind not in ('mechanized', 'helicopter', 'airplane') or role not in (
                    'fighter', 'ground_support', 'auxiliary_support', 'air_support'):
                raise ValueError('Invalid strategic type or battle role.')
            if (kind == 'airplane') != (role == 'air_support'):
                raise ValueError('Only airplanes use the air_support battle role.')
            if kind == 'airplane' and strategy.get('aircraft_role') not in ('fighter', 'bomber', 'sead'):
                raise ValueError('Airplanes require an aircraft role.')
            if 'icon' in strategy and (kind == 'airplane' or strategy['icon'] not in STRATEGIC_ICONS):
                raise ValueError('Invalid strategic icon.')
            visual = strategy.get('visual')
            if isinstance(visual, dict) and set(visual) == {'unit'}:
                self._check_unit(visual['unit'], side, self.mode(battalion))
            elif not isinstance(visual, str) or visual not in VISUALS or VISUALS[visual][0] != kind:
                raise ValueError('Choose a catalog map model or supported legacy visual.')
            support = strategy.get('support')
            if support is not None:
                if (not isinstance(support, dict) or set(support) != {'kind', 'radius_ap'} or
                        support['kind'] not in ('air_defence', 'artillery') or
                        type(support['radius_ap']) not in (int, float) or
                        not math.isfinite(support['radius_ap']) or not 0 < support['radius_ap'] <= 1000 or
                        kind != 'mechanized' or role != ('auxiliary_support' if support['kind'] == 'air_defence' else 'ground_support')):
                    raise ValueError('Invalid strategic support kind, radius or battle role.')
            companies = definition['companies']
            identifiers(companies, battalion['id'])
            if complete and not companies:
                raise ValueError(battalion['id'] + ' needs at least one company.')
            for company in companies:
                name_fields(company)
                if type(company.get('hq')) is not bool:
                    raise ValueError('Company HQ must be true or false.')
                identifiers(company['platoons'], company['id'])
                if complete and not company['platoons']:
                    raise ValueError(company['id'] + ' needs at least one platoon.')
                for platoon in company['platoons']:
                    name_fields(platoon)
                    if type(platoon.get('hq')) is not bool:
                        raise ValueError('Platoon HQ must be true or false.')
                    if complete and not platoon['units']:
                        raise ValueError(platoon['id'] + ' needs at least one unit.')
                    for entry in platoon['units']:
                        pack = packs.get(entry['type'])
                        if not pack:
                            raise ValueError('Unknown pack: ' + entry['type'])
                        # Stock packs include FOBs absent from the visual units.csv.
                        # Keep those existing cards editable by count without inventing catalog rows.
                        if pack['unit'] in self.catalog.units:
                            self._check_unit(pack['unit'], side, self.mode(battalion))
                        elif (entry['type'] not in self.catalog.packs or
                              pack['unit'].rsplit('_', 1)[-1] not in COUNTRIES[side]):
                            raise ValueError('Unknown unit: ' + pack['unit'])
                        if pack['transport']:
                            self._check_unit(pack['transport'], side, 'army')
                            if self.mode(battalion) == 'air':
                                raise ValueError('Aircraft cannot have transports.')
                        _integer(entry['count'], 1, 100, 'Pack count')
                        _integer(pack['experience'], 0, 3, 'Experience')
                        _integer(pack['number'], 1, 10, 'Units per pack')

        fields = {field['id']: field for field in self.aviation['airfields']}
        battalions = {row['id']: row for row in self.battalions}
        used = set()
        turns = self.documents['campaign.yaml']['turns']
        events = {event['id']: event for event in self.documents.get('events.yaml', {}).get('events', [])}
        for wing in self.aviation['wings']:
            identifier = wing['battalion']
            battalion = battalions.get(identifier)
            if not battalion or identifier in used or self.mode(battalion) != 'air':
                raise ValueError('Unknown, duplicate or non-airplane wing: ' + identifier)
            used.add(identifier)
            field = fields.get(wing['airfield'])
            if field is None:
                if complete:
                    raise ValueError(identifier + ' needs an airfield assignment.')
            elif field['side'] != battalion['side']:
                raise ValueError('Wing airfields must belong to the same coalition.')
            available = wing['available']
            if set(available) == {'turn'}:
                _integer(available['turn'], 1, turns, 'Arrival turn')
                arrival = available['turn']
            elif set(available) == {'event', 'choice'}:
                event = events.get(available['event'])
                if not event or event['side'] != battalion['side']:
                    raise ValueError('Wing availability needs an existing friendly event.')
                _integer(available['choice'], 0, len(event.get('choices', [])) - 1, 'Event choice')
                arrival = event.get('trigger', {}).get('turn')
            else:
                raise ValueError('Wing availability requires turn or event + choice.')
            if 'withdraw_turn' in wing:
                _integer(wing['withdraw_turn'], 1, turns, 'Withdrawal turn')
                if arrival is None or wing['withdraw_turn'] <= arrival:
                    raise ValueError('Wing withdrawal must follow a dated arrival.')
            if 'initial_losses' in wing:
                _integer(wing['initial_losses']['max_percent'], 0, 99, 'Initial losses')
        if complete and any(self.mode(b) == 'air' and b['id'] not in used for b in self.battalions):
            raise ValueError('Every airplane needs an air-wing assignment.')

    def _normalize_identifiers(self):
        battalions = self.battalions
        renamed = _named_ids([(row['id'], battalion_id(row['definition']['name'])) for row in battalions])
        for row in battalions:
            row['id'] = renamed[row['id']]

        def references(value):
            if isinstance(value, dict):
                for key, child in list(value.items()):
                    if key in ('battalion', 'spawn') and isinstance(child, str):
                        value[key] = renamed.get(child, child)
                    elif key == 'battalions' and isinstance(child, list):
                        value[key] = [renamed.get(member, member) if isinstance(member, str) else member
                                      for member in child]
                        references(value[key])
                    elif key == 'member_ai' and isinstance(child, dict):
                        value[key] = {renamed.get(member, member): plan for member, plan in child.items()}
                        references(value[key])
                    else:
                        references(child)
            elif isinstance(value, list):
                for child in value:
                    references(child)

        for name in ('deployments.yaml', 'aviation.yaml', 'reinforcements.yaml',
                     'events.yaml', 'production.yaml', 'ai.yaml'):
            if name in self.documents:
                references(self.documents[name])
        deployments = self.documents['deployments.yaml']['deployments']
        known = {row['id'] for row in battalions}
        deployment_ids = _named_ids([(row['id'], 'dep_' + row['battalion'] if row['battalion'] in known else row['id'])
                                     for row in deployments])
        for row in deployments:
            row['id'] = deployment_ids[row['id']]
        for order in self.documents.get('ai.yaml', {}).get('orders', []):
            order['unit'] = deployment_ids.get(order['unit'], order['unit'])

    def _ensure_deployments(self):
        deployments = self.documents['deployments.yaml']['deployments']
        deployed = {row['battalion'] for row in deployments}
        for battalion in self.battalions:
            if self.mode(battalion) == 'air' or battalion['id'] in deployed:
                continue
            definition = battalion['definition']
            state = definition.get('initial_state', {})
            strategy = definition['strategic']
            points = pawn_action_points(strategy['type'], (strategy.get('support') or {}).get('kind'),
                                        state.get('action_points'))
            deployments.append({
                'id': unique_id('dep_' + battalion['id'], deployments),
                'battalion': battalion['id'], 'side': battalion['side'],
                'position': [-1, -1], 'fatigue': state.get('fatigue', 0),
                'action_points': points, 'frozen_turns': 0})
            deployed.add(battalion['id'])

    def save(self):
        from .terrain_campaign import _commit

        self.validate()
        # Protect all inspected YAML, including dependencies and additional force files.
        current_paths = {p.relative_to(self.folder).as_posix() for p in self.folder.glob('*.yaml')}
        current_paths.update(p.relative_to(self.folder).as_posix()
                             for p in (self.folder / 'battalions').glob('*.yaml'))
        expected_paths = {name for name, raw in self.originals.items() if raw is not None}
        if current_paths != expected_paths:
            raise ValueError('Campaign file list changed; reopen the campaign before saving.')
        self._normalize_identifiers()
        self._ensure_deployments()
        self.validate()
        if not self.dirty:
            return None
        from .localisation import bilingual_strings
        names = {text for name in self.force_files for text in bilingual_strings(self.documents[name])}
        for language, table in self.documents['localization.yaml']['translations'].items():
            if language not in ('en', 'ru'):
                for text in sorted(names):
                    table.setdefault(text, 'NA')
        documents = {name: yaml.safe_dump(doc, sort_keys=False, allow_unicode=True).encode('utf-8')
                     for name, doc in self.documents.items() if doc != self.saved[name]}
        if not documents:
            return None
        backups = safe_child(self.folder, 'backups')
        backups.mkdir(exist_ok=True)
        number = 1
        while (backups / f'backup-{number:02d}').exists():
            number += 1
        backup = f'backups/backup-{number:02d}'
        _commit(self.folder, documents, self.originals, backup)
        for name, raw in documents.items():
            self.originals[name] = raw
        self.saved = copy.deepcopy(self.documents)
        return self.folder / backup
