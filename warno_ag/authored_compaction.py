"""Compact release scripts; verify remapping against the authored reference."""
from pathlib import Path

from .bruderkrieg_script_layout import tag_guid
from .cndf import decode
from .script_compaction import compact_script, verify_compaction


def script_root(graph):
    matches = [index for index, path in graph['exports'].items()
               if path == '$/GDScript/RootDescriptor']
    if len(matches) != 1:
        raise ValueError('Missing or ambiguous exported script root')
    return matches[0]


def release_roots(graph, compiled):
    databases = [obj for obj in graph['objects']
                 if obj['class'] == 'TCutsceneDescriptorDatabase']
    if len(databases) != 1 or not databases[0]['is_top_object']:
        raise ValueError('Release script requires one top-level cutscene database')
    lists = [prop['value'] for prop in databases[0]['properties']
             if prop['property_name'] == 'CutsceneDescriptorList']
    if len(lists) != 1 or lists[0].get('items') != [] or lists[0].get('length') != 0:
        raise ValueError('Authored cutscene database must not retain stock cinematics')
    registered_guids = None
    if compiled['adapter'].get('strategic_map'):
        from .map_registration import campaign_map_items
        registered_guids = {row['guid'] for row in campaign_map_items(compiled)}
    return [script_root(graph), databases[0]['id']] + [
        obj['id'] for obj in graph['objects'] if obj['class'].startswith('TGDTag')
        and (registered_guids is None or tag_guid(obj) in registered_guids)]


def release_script(raw, compiled):
    _, graph = decode(raw)
    return compact_script(raw, release_roots(graph, compiled))


def validate_pawn_imports(graph, pawns):
    required = {path for path in graph['imports'].values() if path.startswith('$/GFX/Pawn/')}
    missing = required - set(pawns['exports'].values())
    if missing:
        raise ValueError('Unresolved script Pawn import: ' + sorted(missing)[0])
    return {'resolved_pawn_imports': len(required)}


def verify_release_script(raw, compiled):
    from .bruderkrieg import GAME_DATA, build_authored_definition, _payloads
    from .campaign_identity import campaign_identity
    _, target = decode(raw)
    if set(target['imports']) != set(range(len(target['imports']))):
        raise ValueError('Compaction changed reference tables or non-dense import indices')
    root = target['objects'][script_root(target)]
    scenario = campaign_identity(compiled)['scenario']
    layouts = {
        'TGDDescriptorLaunchEffetStandard': (
            '201602', f'NDF/Scenarios/GDScript/{scenario}.ndfbin'),
        'TGDDescriptorLaunchEffetMap': (
            '212400', f'NDF/Scenarios/{scenario}/GDScript.txn'),
    }
    if root['class'] not in layouts:
        raise ValueError(f'Unsupported release script root class: {root["class"]}')
    revision, script_path = layouts[root['class']]
    release_roots(target, compiled)
    from .game_paths import compatibility_root
    localisation = compatibility_root() / 'Gen/Localisation/Localisation'
    source = (GAME_DATA / revision / 'Scenarios' /
              'CampagneStrat_Bruderkrieg_Definition.dat')
    reference_definition, _ = build_authored_definition(
        compiled, localisation, source=source)
    reference = _payloads(reference_definition)[script_path]
    _, source = decode(reference)
    roots = release_roots(source, compiled)
    _, expected = compact_script(reference, roots)
    report = verify_compaction(reference, raw, roots, expected['object_map'])
    return reference, report
