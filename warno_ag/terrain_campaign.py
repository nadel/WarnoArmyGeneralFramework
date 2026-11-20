"""Export a terrain snapshot into an existing campaign without game tools."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import random
import re
import tempfile
import uuid

import yaml

from .localisation import bilingual_strings
from .storage import safe_child
from .strategic_map_contract import CAMPAIGN_GRID_DIMENSIONS, validate_campaign_grid
from .terrain_project import ENTRY_KEYS, _read


def _json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def _yaml(value):
    return yaml.dump(value, Dumper=getattr(yaml, 'CSafeDumper', yaml.SafeDumper),
                     allow_unicode=True, sort_keys=False).encode('utf-8')


def _digest(value):
    return hashlib.sha256(_json(value)).hexdigest()


def _merge_map(project, previous, same_campaign):
    result = copy.deepcopy(previous)
    result.update(schema=1, strategic_grid=copy.deepcopy(project.map['strategic_grid']))
    for key in (*ENTRY_KEYS.values(), 'markers'):
        incoming = copy.deepcopy(project.map.get(key, []))
        if same_campaign:
            if key in project.map:
                result[key] = incoming
            continue
        entries = result.setdefault(key, []) if key in project.map else result.get(key, [])
        for entry in incoming:
            match = next((i for i, old in enumerate(entries)
                          if entry.get('id') is not None and old.get('id') == entry['id']), None)
            if match is None and key in ('flags', 'labels', 'influence_sources'):
                cell = project.cell_at(*entry['position'])
                if cell is not None:
                    match = next((i for i, old in enumerate(entries)
                                  if project.cell_at(*old['position']) == cell), None)
            if match is None:
                entries.append(entry)
            else:
                # Cell-based flag/label names change when a grid is regenerated;
                # retain IDs used by campaign victory rules and AI routes.
                if 'id' in entries[match]:
                    entry['id'] = entries[match]['id']
                if key == 'flags' and re.fullmatch(r'Flag r\d+c\d+', entry.get('name', {}).get('en', '')):
                    entry['name'] = entries[match]['name']
                entries[match] = {**entries[match], **entry}
    return result


def _translations(document, campaign, map_data):
    result = copy.deepcopy(document)
    texts = set(bilingual_strings(map_data))
    policy = campaign.get('victory')
    flags = {flag['id']: flag for flag in map_data.get('flags', [])}
    if policy and all(policy.get(side + '_capture') in flags for side in ('nato', 'pact')):
        texts.add('NATO: capture ' + flags[policy['nato_capture']]['name']['en'])
        texts.add('PACT: ' + ('hold ' + flags[policy['nato_capture']]['name']['en']
                            if policy['time_limit'] == 'pact' else
                            'capture ' + flags[policy['pact_capture']]['name']['en']))
    for language, table in result['translations'].items():
        if language in ('en', 'ru'):
            continue
        for text in sorted(texts):
            # Keep placeholders/coalition tokens that the compiler validates.
            tokens = re.findall(r'#(?:US|SOV)\b|%\d+', text)
            table.setdefault(text, ' '.join(['NA', *tokens]))
    return result


def _review(project, destination, previous_world, map_data, unit_documents):
    previous_geo = previous_world.get('georeference') or {}
    current_geo = project.world.get('georeference') or {}
    geographic_change = (previous_geo.get('bounds_wgs84') != current_geo.get('bounds_wgs84')
                         or previous_geo.get('raster_origin') != current_geo.get('raster_origin')
                         or previous_geo.get('scale') != current_geo.get('scale'))
    geometry_change = previous_world.get('bounds') != project.world['bounds']
    points = []
    for key in (*ENTRY_KEYS.values(), 'markers'):
        points.extend((key, entry) for entry in map_data.get(key, []))
    for filename, key in (('deployments.yaml', 'deployments'), ('aviation.yaml', 'airfields'),
                          ('production.yaml', 'deployment_points')):
        path = safe_child(destination, filename)
        if path.is_file():
            document = unit_documents.get(filename)
            points.extend((key, entry) for entry in
                          (document if document is not None else _read(path)).get(key, []))
    placements = project.campaign_units.placements(project) if project.campaign_units else {}
    review = []
    for kind, entry in points:
        if 'position' not in entry:
            continue
        reasons = []
        if geographic_change:
            reasons.append('Geographic bounds or orientation changed')
        if geometry_change:
            reasons.append('Native world bounds changed')
        cell = project.cell_at(*entry['position'])
        if cell is None:
            reasons.append('Position is outside the new terrain grid')
        elif kind in ('deployments', 'flags', 'deployment_points') and \
                project.cells[cell]['terrain'] == 'StrategicWater':
            reasons.append('Position is on water in the new terrain')
        layer = {'deployments': 'army', 'airfields': 'aviation'}.get(kind)
        if 'Overlaps another unit' in placements.get((layer, entry.get('id')), {}).get('reasons', []):
            reasons.append('Overlaps another unit')
        if reasons:
            review.append({'kind': kind, 'id': entry.get('id'),
                           'position': entry['position'], 'reasons': reasons})
    return geographic_change, geometry_change, review


def _commit(destination, documents, originals, backup):
    """Stage every output before replacing files; restore the set on a write failure."""
    changed = {name: raw for name, raw in documents.items() if originals[name] != raw}
    if not changed:
        return
    with tempfile.TemporaryDirectory(prefix='.terrain-export-', dir=destination) as temporary:
        staging = Path(temporary)
        for name, raw in changed.items():
            target = safe_child(staging, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        if backup:
            backup_root = safe_child(destination, backup)
            backup_root.mkdir(parents=True, exist_ok=False)
            for name in changed:
                if originals[name] is not None:
                    target = safe_child(backup_root, name)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(originals[name])
            (backup_root / 'manifest.json').write_bytes(_json({
                'replaced': [name for name in changed if originals[name] is not None],
                'created': [name for name in changed if originals[name] is None]}))
        replaced = []
        try:
            for name, original in originals.items():
                target = safe_child(destination, name)
                current = target.read_bytes() if target.exists() else None
                if current != original:
                    raise ValueError('Campaign files changed during export; retry after saving your edits')
            for name in changed:
                target = safe_child(destination, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(safe_child(staging, name), target)
                replaced.append(name)
        except BaseException:
            for name in reversed(replaced):
                target = safe_child(destination, name)
                if originals[name] is None:
                    target.unlink()
                else:
                    restored = safe_child(staging, name)
                    restored.write_bytes(originals[name])
                    os.replace(restored, target)
            raise


def campaign_objective_context(project, folder):
    """Preview the same merged flags that campaign export will write."""
    destination = Path(folder).resolve()
    campaign = _read(safe_child(destination, 'campaign.yaml'))
    previous_map = _read(safe_child(destination, 'map.yaml'))
    return campaign, _merge_map(project, previous_map, destination == project.folder)


def configure_objectives(campaign, map_data, settings):
    """Validate objective choices before staging any campaign changes."""
    if not isinstance(settings, dict) or set(settings) != {
            'defender', 'pact_capture', 'nato_capture', 'turns', 'score_to_win'}:
        raise ValueError('Define defender, both capture objectives, turns and score_to_win')
    if settings['defender'] not in ('nato', 'pact'):
        raise ValueError('Choose NATO or Pact as defender')
    flags = {row['id']: row for row in map_data.get('flags', [])}
    for side, owner in (('pact', 'nato'), ('nato', 'pact')):
        flag = flags.get(settings[side + '_capture'])
        if flag is None or flag.get('initial_owner') != owner:
            raise ValueError(f'{side.upper()} capture objective must be a flag initially owned by {owner.upper()}')
    for field, minimum in (('turns', 2), ('score_to_win', 1)):
        if type(settings[field]) is not int or settings[field] < minimum:
            raise ValueError(f'{field} must be an integer >= {minimum}')
    result = copy.deepcopy(campaign)
    result.update(turns=settings['turns'], score_to_win=settings['score_to_win'])
    result['victory'] = {**result.get('victory', {}),
        'nato_capture': settings['nato_capture'], 'pact_capture': settings['pact_capture'],
        'time_limit': settings['defender']}
    return result


def export_to_campaign(project, folder, objectives=None):
    destination = Path(folder).resolve()
    if not destination.is_dir():
        raise ValueError('Choose an existing campaign folder')
    required = ('campaign.yaml', 'profile.yaml', 'map.yaml', 'world.yaml')
    for name in required:
        if not safe_child(destination, name).is_file():
            raise ValueError('Campaign folder must contain ' + ', '.join(required))
    watched = (*required, 'artwork/heightmap.png', 'artwork/surface.png',
               'artwork/surface.webp', 'GEODATA.json', 'localization.yaml', 'terrain-export.json',
               'aviation.yaml', 'deployments.yaml', 'production.yaml')
    originals = {name: (safe_child(destination, name).read_bytes()
                       if safe_child(destination, name).exists() else None) for name in watched}
    campaign, profile, previous_map, previous_world = (
        _read(safe_child(destination, name)) for name in required)
    unit_documents = (project.campaign_units.export_documents(destination, originals)
                      if project.campaign_units else {})
    if 'strategic_map' not in profile:
        raise ValueError('Campaign profile must contain a strategic_map definition')
    identifier = campaign.get('id', '')
    if not isinstance(identifier, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,47}', identifier):
        raise ValueError('Campaign must have a valid lowercase id')
    if project.map['strategic_grid']['dimensions'] != CAMPAIGN_GRID_DIMENSIONS:
        raise ValueError('Export to campaign requires a 101 x 101 terrain grid; regenerate the import first')
    same_campaign = destination == project.folder
    map_data = _merge_map(project, previous_map, same_campaign)
    targets = [row['id'] for key in ('flags', 'waypoints') for row in map_data.get(key, [])]
    if len(targets) != len(set(targets)):
        raise ValueError('Merged flags and waypoints have duplicate IDs; rename the conflicting terrain entry')
    if objectives is not None:
        campaign = configure_objectives(campaign, map_data, objectives)
    world = copy.deepcopy(project.world)
    # Campaign exports are repeatable. Ordinary terrain Export still rerolls scenery.
    seed = _digest({'grid': map_data['strategic_grid'], 'bounds': world['bounds']})
    world['objects'] = project.generate_objects(random.Random(seed))
    images = {}
    for key in ('heightmap', 'surface'):
        if 'file' not in world[key]:
            raise ValueError('Export to campaign requires file-based heightmap and surface images')
        suffix = '.webp' if key == 'surface' and Path(world[key]['file']).suffix.lower() == '.webp' else '.png'
        relative = f'artwork/{key}{suffix}'
        images[relative] = project.asset_path(world[key]['file']).read_bytes()
        world[key]['file'] = relative
    inputs = {key: value for key, value in world.items() if key not in ('id', 'map_name', 'georeference')}
    digest = _digest({'world': inputs, 'grid': map_data['strategic_grid'],
                      'images': {name: hashlib.sha256(raw).hexdigest() for name, raw in images.items()}})
    world['map_name'] = f'AGF_{identifier}_{digest[:12]}'
    profile = copy.deepcopy(profile)
    profile['bounds'] = list(world['bounds'])
    profile['strategic_map'].update(map_name=world['map_name'],
        dimensions=dict(CAMPAIGN_GRID_DIMENSIONS), bounds=list(world['bounds']),
        playable_bounds=list(project.grid.bounds), render_cases=copy.deepcopy(world['render_cases']))
    validate_campaign_grid(profile['strategic_map'], map_data['strategic_grid'])
    geo_changed, geometry_changed, review = _review(project, destination, previous_world, map_data,
                                                   unit_documents)
    documents = {'world.yaml': _yaml(world), 'map.yaml': _yaml(map_data),
                 'profile.yaml': _yaml(profile), **images,
                 **{name: _yaml(document) for name, document in unit_documents.items()}}
    if objectives is not None:
        documents['campaign.yaml'] = _yaml(campaign)
    geo_path = safe_child(project.folder, 'geodata.json')
    previous_provenance = safe_child(destination, 'GEODATA.json')
    provenance = (_read(geo_path) if geo_path.is_file() else
                  _read(previous_provenance) if same_campaign and previous_provenance.is_file() else {})
    provenance.update(world_source='world.yaml', heightmap=world['heightmap']['file'],
                      surface=world['surface']['file'], georeference=world.get('georeference'),
                      source_rasters={name: hashlib.sha256(raw).hexdigest() for name, raw in images.items()})
    for key in ('preview', 'strategic_grid_cells', 'grid_coordinates'):
        provenance.pop(key, None)  # Those generated files remain in the import folder.
    documents['GEODATA.json'] = _json(provenance)
    localization = safe_child(destination, 'localization.yaml')
    if localization.is_file():
        documents['localization.yaml'] = _yaml(_translations(_read(localization), campaign, map_data))
    changed = [name for name, raw in documents.items() if originals[name] != raw]
    backup = '.terrain-export-backups/' + uuid.uuid4().hex if changed else None
    report = {'format': 'agf-campaign-terrain-export/v1', 'campaign_id': identifier,
              'map_name': world['map_name'], 'bake_inputs_sha256': digest,
              'geographic_bounds_changed': geo_changed, 'world_bounds_changed': geometry_changed,
              'previous_georeference': previous_world.get('georeference'),
              'georeference': world.get('georeference'),
              'previous_world_bounds': previous_world.get('bounds'), 'world_bounds': world['bounds'],
              'placement_review': review, 'scenery_objects': len(world['objects']),
              'backup_directory': backup, 'changed_files': changed}
    report_path = safe_child(destination, 'terrain-export.json')
    if not changed and report_path.is_file():
        # Retain the last backup location on an unchanged repeat export.
        report['backup_directory'] = _read(report_path).get('backup_directory')
    documents['terrain-export.json'] = _json(report)
    _commit(destination, documents, originals, backup)
    if project.campaign_units:
        project.campaign_units.accept_export(project.campaign_units,
            {name: documents[name] for name in unit_documents})
    return report
