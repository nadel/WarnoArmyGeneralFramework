"""Export portable SAV3 pawn lookup data from a completed campaign build.

Run after scripts/campaign.py build. Uses the packaged native graphs and that
build's compiler workspace, never the current campaign authoring directory.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path, PureWindowsPath
import re
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from warno_ag.cndf import decode
from warno_ag.full_campaign import _trad_data
from warno_ag.game_resources import GameResources
from warno_ag.generated_ndf import generated_layout, graph_path
from warno_ag.label_tokens import label_token_key
from warno_ag.strategic_map_contract import validate_map_scale


FILENAME = 'campaign_pawn_reference.json'
EQUIPMENT_MEMBERS = (
    'GameData/Generated/Gameplay/TacticalUnits.ndf',
    'GameData/Generated/Gameplay/Gfx/BuildingDescriptors.ndf',
)
ZERO_GUID = str(uuid.UUID(int=0))


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def file_sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def fingerprint(reference):
    """Keep the captured-build proof reader's canonical fingerprint contract."""
    return sha256(json.dumps({k: v for k, v in reference.items() if k != 'reference_id'},
                            ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                            allow_nan=False).encode('utf-8'))


def write_json(path, data):
    """Publish a complete UTF-8 document, preserving an existing file on failure."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='\n',
                                         dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')
        temporary.replace(path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def equipment_names(game_root, workspace):
    """Read English game labels, then overlay the build's cooked unit labels."""
    names, sources = {}, {}
    for entry in sorted(GameResources(game_root).shared().entries, key=lambda row: row.path):
        if entry.path.endswith('/UNITS-US.dic'):
            raw = entry.read()
            names.update(_trad_data(raw))
            sources[entry.path] = sha256(raw)
    if not names:
        raise ValueError('Installed game has no English UNITS dictionary')
    for path in sorted((workspace / 'Gen/Localisation/Localisation').rglob('UNITS-US.dic')):
        raw = path.read_bytes()
        names.update(_trad_data(raw))
        sources['workspace/' + path.relative_to(workspace).as_posix()] = sha256(raw)
    return names, sources


def equipment_catalog(workspace, names):
    """Resolve GUIDs from final compiler inputs, including building-type packs."""
    catalog, by_descriptor, members = {}, {}, {}
    for member in EQUIPMENT_MEMBERS:
        raw = (workspace / member).read_bytes()
        members[member] = sha256(raw)
        blocks = re.split(r'\bexport\s+(\w+)\s+is\s+TEntityDescriptor\s*\(',
                          raw.decode('utf-8-sig'))
        if len(blocks) == 1:
            raise ValueError('No equipment definitions in ' + member)
        for descriptor, body in zip(blocks[1::2], blocks[2::2]):
            match = re.match(r'\s*DescriptorId\s*=\s*GUID:\{([\da-fA-F-]{36})\}', body)
            if not match:
                raise ValueError('Equipment lacks a descriptor GUID: ' + descriptor)
            guid = str(uuid.UUID(match[1]))
            if descriptor in by_descriptor or guid in catalog:
                raise ValueError('Duplicate equipment descriptor/GUID: ' + descriptor)
            tokens = re.findall(r'\bNameToken\s*=\s*[\'\"](\w+)[\'\"]', body)
            name = names.get(bytes.fromhex(label_token_key(tokens[0]))) if len(tokens) == 1 else None
            row = dict(descriptor=descriptor, name=name or descriptor)
            if not name:
                row['name_source'] = 'technical descriptor label; English label unavailable'
            catalog[guid] = row
            by_descriptor[descriptor] = guid
    return catalog, by_descriptor, members


def properties(obj):
    return {prop['property_name']: prop['value'] for prop in obj['properties']}


def built_pawn_icon(modules, objects):
    """Read the map icon selected by the verified native pawn descriptor."""
    label = modules.get('TStrategicLabelModuleDescriptor')
    if label is None:
        raise ValueError('Built pawn lacks a strategic icon')
    texture = objects[label['BackgroundTexture']['object_id']]
    icons = [item['value'] for item in properties(texture)['Values']['items']]
    if len(icons) != 2 or not isinstance(icons[1], str):
        raise ValueError('Built pawn has an invalid strategic icon pair')
    icon = icons[1].removeprefix('Texture_STRATEGIC_')
    if (not icon or icons[1] != 'Texture_STRATEGIC_' + icon
            or icons[0] != 'Texture_STRATEGIC_RTS_H_' + icon):
        raise ValueError('Built pawn has mismatched strategic icons')
    return icon


def native_definitions(compiled, graphs, by_descriptor):
    exports = {}
    for name, graph in graphs.items():
        exports[name] = {}
        for index, path in graph['exports'].items():
            key = path.rsplit('/', 1)[-1]
            if key in exports[name]:
                raise ValueError('Ambiguous native export: ' + key)
            exports[name][key] = graph['objects'][int(index)]
    definitions = []
    for source in compiled['battalions'] + compiled['aviation']['airfields']:
        is_pawn = 'oob' in source
        native = properties(exports['Pawn'][source['unit_export']])
        modules = {graphs['Pawn']['objects'][ref['object_id']]['class']:
                   properties(graphs['Pawn']['objects'][ref['object_id']])
                   for ref in native['ModulesDescriptors']['items'] if ref['type'] == 'obj_ref'}
        definition = dict(
            id=source['id'],
            name=(source['oob']['localized_name'] if is_pawn else source['name'])['en'],
            side=source['side'],
            country=source['oob']['country'] if is_pawn else source['country'],
            kind=source['definition']['strategic']['type'] if is_pawn else 'airfield',
            descriptor=source['unit_export'],
            descriptor_guid=str(uuid.UUID(hex=native['DescriptorId']['value_hex'])),
            module_classes=sorted(modules))
        if is_pawn:
            definition['icon'] = built_pawn_icon(modules, graphs['Pawn']['objects'])
            deck_id = modules['TDeckModuleDescriptor']['DeckIdentifier']['value']
            deck = properties(exports['Deck'][source['oob']['deck_export']])
            if deck_id != deck['DeckIdentifier']['value'] or deck_id != source['oob']['deck_id']:
                raise ValueError('Compiled/native pawn-to-deck mismatch: ' + source['id'])
            division = deck['DeckDivision']['value'].rsplit('/', 1)[-1]
            definition.update(deck_identifier=deck_id,
                division_guid=str(uuid.UUID(hex=properties(exports['Division'][division])['DescriptorId']['value_hex'])),
                packs=[], companies=[])
            for item in deck['DeckPackList']['items']:
                pack = properties(graphs['Deck']['objects'][item['object_id']])
                unit = pack['UnitDescriptor']['value'].rsplit('/', 1)[-1]
                transport = pack.get('TransporterDescriptor', {}).get('value', '').rsplit('/', 1)[-1]
                definition['packs'].append(dict(unit_guid=by_descriptor[unit],
                    transport_guid=by_descriptor[transport] if transport else ZERO_GUID,
                    quantity=pack['Number']['value']))
            for item in deck['DeckCombatGroupList']['items']:
                company = properties(graphs['Deck']['objects'][item['object_id']])
                platoons = []
                for entry in company['SmartGroupList']['items']:
                    platoon = properties(graphs['Deck']['objects'][entry['object_id']])
                    platoons.append([[pair['key']['value'], pair['value']['value']]
                                     for pair in platoon['PackIndexUnitNumberList']['items']])
                definition['companies'].append(platoons)
        definitions.append(definition)
    for key in ('id', 'descriptor_guid'):
        if len({row[key] for row in definitions}) != len(definitions):
            raise ValueError('Ambiguous built entity ' + key)
    return definitions


def built_georeference(build_output, compiled, files):
    """Use the retained, hash-checked world from this build, never authoring YAML."""
    report_path = build_output / 'build/editor-package-report.json'
    report = json.loads(report_path.read_text(encoding='utf-8'))
    bake = report.get('steps', {}).get('world_bake')
    if bake is None:
        return None  # Stock/nongeographic campaigns remain usable by save IO.
    prepared = build_output / 'world-source'
    if not prepared.is_dir():
        prepared = Path(bake['prepared_source'])
    source_path = prepared / 'world-source.json'
    world_path = prepared / 'compiled/world.compiled.json'
    if not source_path.is_file() or not world_path.is_file():
        raise ValueError('Retain this build\'s world-source folder to export its geographic reference')
    source_raw, world_raw = source_path.read_bytes(), world_path.read_bytes()
    source, world = json.loads(source_raw), json.loads(world_raw)
    contract = compiled['adapter']['strategic_map']
    if (not bake.get('bake_verified') or source.get('format') != 'agf-world-source-v1'
            or world.get('format') != 'agf-world-compiled-v1'
            or sha256(world_raw) != source.get('compiled_world_sha256')
            or any(row.get('map_name') != contract['map_name'] for row in (source, world, bake))
            or world.get('bounds') != contract['bounds']
            or world.get('raster_axes') != 'columns_x_rows_y'
            or source.get('source_inventory') != bake.get('source_inventory')):
        raise ValueError('Retained world metadata does not match the verified campaign build')
    files.update({'build/editor-package-report.json': sha256(report_path.read_bytes()),
                  'world-source/world-source.json': sha256(source_raw),
                  'world-source/compiled/world.compiled.json': sha256(world_raw)})
    geo = world.get('georeference')
    if geo is None:
        return None
    bounds, native = geo.get('bounds_wgs84'), world['bounds']
    if (geo.get('crs') != 'EPSG:4326' or geo.get('raster_origin') not in ('northwest', 'southwest')
            or any(not isinstance(v, list) or len(v) != 4 for v in (bounds, native))
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in bounds + native)
            or not -180 <= bounds[0] < bounds[2] <= 180 or not -90 <= bounds[1] < bounds[3] <= 90
            or not native[0] < native[2] or not native[1] < native[3]):
        raise ValueError('Invalid geographic bounds/orientation in the retained compiled world')
    result = dict(format='warno-map-georeference', schema_version=1, crs='EPSG:4326',
                  map_name=contract['map_name'], native_bounds=native, bounds_wgs84=bounds,
                  raster_origin=geo['raster_origin'],
                  provenance=dict(compiled_world_sha256=sha256(world_raw),
                                  world_source_sha256=world['source_sha256'],
                                  geodata_source_sha256=geo['source_sha256']))
    if 'scale' in geo:
        result['scale'] = validate_map_scale(geo['scale'])
    return result


def build_reference(build_output, workspace, game_root):
    build_output, workspace = Path(build_output).resolve(), Path(workspace).resolve()
    files = {}

    def read(relative):
        raw = (build_output / relative).read_bytes()
        files[relative] = sha256(raw)
        return raw

    compiled = json.loads(read('build/package/compiled/campaign.compiled.json'))
    gen = build_output / 'build/package/candidate/Gen'
    generated_layout(gen)
    graphs = {}
    for name in ('Pawn', 'Deck', 'Division'):
        path = graph_path(gen, 'GFX/' + name)
        graphs[name] = decode(read(path.relative_to(build_output).as_posix()))[1]
    version_member = 'GameData/System/CurrentSavingVersion.ndf'
    version_raw = (workspace / version_member).read_bytes()
    versions = re.findall(r'^\s*VersionNum\s*=\s*(\d+)\s*$', version_raw.decode('utf-8-sig'), re.MULTILINE)
    if versions != ['11']:
        raise ValueError('Pawn reference supports only serialization revision 11')
    receipt = json.loads((workspace / 'agf-compiler-workspace.json').read_text(encoding='utf-8'))
    archive_hash = file_sha256(workspace / 'base.zip')
    if receipt['base_zip_sha256'] != archive_hash:
        raise ValueError('Compiler archive does not match its workspace receipt')
    names, name_sources = equipment_names(game_root, workspace)
    catalog, by_descriptor, members = equipment_catalog(workspace, names)
    members[version_member] = sha256(version_raw)
    definitions = native_definitions(compiled, graphs, by_descriptor)
    scenarios = sorted((build_output / 'build/package/candidate/Scenarios').glob('CampagneStrat_*_Definition.dat'))
    if len(scenarios) != 1:
        raise ValueError('Expected exactly one built campaign scenario')
    read(scenarios[0].relative_to(build_output).as_posix())
    geography = built_georeference(build_output, compiled, files)
    reference = dict(format='warno-captured-build-proof-reference', schema_version=1,
        campaign_id=compiled['campaign']['id'], campaign_name=compiled['campaign']['title']['en'],
        scenario=scenarios[0].name.removesuffix('_Definition.dat'),
        supported_profile='serialization-11-compact-component-pools-v1',
        definitions=definitions, equipment=catalog,
        provenance=dict(captured_files=files, compiler_archive_sha256=archive_hash,
                        compiler_members=members, equipment_name_sources=name_sources),
        scope='Static pawn lookup data from the packaged campaign and its compiler inputs; '
              'save decoding remains bounded to the tested serialization profile.')
    if geography is not None:
        geography['coordinate_reference'] = 'warno:' + reference['scenario']
        reference['georeference'] = geography
    reference['reference_id'] = 'sha256:' + fingerprint(reference)
    return reference


def export_reference(build_output, *, workspace=None, game_root=None, output=None):
    build_output = Path(build_output).resolve()
    report = json.loads((build_output / 'build/editor-package-report.json').read_text(encoding='utf-8'))
    if report.get('format') != 'agf-editor-public-package/v1' or not report.get('steps', {}).get('verification'):
        raise ValueError('Expected a successfully verified campaign build')
    workspace = Path(workspace or report['compiler_workspace'])
    reference = build_reference(build_output, workspace, game_root or report['game_root'])
    output = Path(output).resolve() if output else build_output / FILENAME
    # The export is a sidecar; never permit overwriting a build input.
    if output == build_output / 'build-result.json' or any(
            output.is_relative_to(root.resolve()) for root in (build_output / 'build', workspace)):
        raise ValueError('Reference output must not overwrite build/compiler inputs')
    write_json(output, reference)
    result_path = build_output / 'build-result.json'
    result = json.loads(result_path.read_text(encoding='utf-8'))
    recorded_output = str(output)
    recorded_compiled = result.get('compiled')
    if (os.name != 'nt' and isinstance(recorded_compiled, str)
            and re.match(r'^[A-Za-z]:[\\/]', recorded_compiled)
            and output.is_relative_to(build_output)):
        original_root = PureWindowsPath(recorded_compiled).parents[1]
        recorded_output = str(original_root.joinpath(*output.relative_to(build_output).parts))
    result['pawn_reference'] = dict(path=recorded_output, reference_id=reference['reference_id'],
                                    sha256=file_sha256(output))
    write_json(result_path, result)
    return result['pawn_reference']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build_output', type=Path, help='Run-TestBuild output folder')
    parser.add_argument('--workspace', type=Path, help='Override recorded compiler workspace (e.g. moved build)')
    parser.add_argument('--game', type=Path, help='Override recorded installed game directory')
    parser.add_argument('--output', type=Path, help='Default: BUILD_OUTPUT/' + FILENAME)
    args = parser.parse_args()
    print(json.dumps(export_reference(args.build_output, workspace=args.workspace,
                                     game_root=args.game, output=args.output), indent=2))


if __name__ == '__main__':
    main()
