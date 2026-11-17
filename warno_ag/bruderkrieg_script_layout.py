"""Revision-specific object and tag fields in pinned Bruderkrieg scripts."""
import struct

from .scenario_layout import UnsupportedScenarioLayoutError


PINNED_SCRIPT_CLASSES = {
    282: 'TGDDescriptorLaunchEffetStandard',
    283: 'TGDVariableCamp', 284: 'TGDVariableCamp',
    290: 'TGDDescriptorSequential', 291: 'TGDDescriptorSequential',
    296: 'TGDDescriptorChangePawnActionPoint',
    298: 'TGDDescriptorEncapsuleCutscene', 299: 'TGDDescriptorEncapsuleCutscene',
    300: 'TGDDescriptorEncapsuleCutscene', 301: 'TGDDescriptorSimultaneous',
    309: 'TGDVariableUnitGroup', 318: 'TGDDescriptorSequential',
    315: 'TGDDescriptorSetNumberMaxTurn', 316: 'TGDDescriptorSequential',
    317: 'TGDDescriptorSequential', 319: 'TGDDescriptorSequential',
    325: 'TGDDescriptorAddUnitGroupListToUnitGroup',
    344: 'TGDVariableInteger', 349: 'TGDDescriptorWaitDuration',
    352: 'TGDDescriptorWaitDuration',
    353: 'TGDDescriptorSimultaneous', 365: 'TGDTagUnitGroup',
    381: 'TGDVariableInteger', 384: 'TGDDescriptorGereObjectif',
    385: 'TGDDescriptorGereObjectif', 386: 'TGDDescriptorGereObjectifWithVariableOwner',
    387: 'TGDDescriptorGereObjectifWithVariableOwner',
    390: 'TGDDescriptorSimultaneous', 391: 'TGDDescriptorSimultaneous',
    402: 'TGDDescriptorSequential', 406: 'TGDVariableInteger',
    403: 'TGDDescriptorSequential', 407: 'TGDDescriptorSequential',
    409: 'TGDConditionVariable', 410: 'TGDVariableInteger',
    418: 'TGDDescriptorSimultaneous', 422: 'TGDDescriptorSimultaneous',
    423: 'TGDDescriptorSimultaneous', 424: 'TGDDescriptorSimultaneous',
    388: 'TGDDescriptorSimultaneous', 389: 'TGDDescriptorSimultaneous',
    448: 'TGDDescriptorSequential', 454: 'TGDOperatorIntegerCompare',
    471: 'TGDDescriptorSequential', 514: 'TGDDescriptorIfThenElse',
    528: 'TGDDescriptorCompetition', 529: 'TGDDescriptorChangePawnActionPoint',
    586: 'TGDVariableInteger', 588: 'TGDDescriptorSequential',
    616: 'TGDDescriptorWaitCondition', 617: 'TGDDescriptorDrawLabelOnPosition',
    618: 'TGDDescriptorSequential', 619: 'TGDDescriptorSetEffect',
    688: 'TGDDescriptorTriggerEndGame', 690: 'TGDDescriptorSequential',
    691: 'TGDDescriptorSequential', 746: 'TGDVariableInteger',
    747: 'TGDDescriptorModifieVariableInteger',
    748: 'TGDDescriptorWaitCondition', 749: 'TGDDescriptorWaitCondition',
    871: 'TGDOperatorIntegerCompare',
    920: 'TGDDescriptorTriggerEndGame', 924: 'TGDDescriptorTriggerEndGame',
}


def script_revision(graph):
    roots = [index for index, path in graph['exports'].items()
             if path == '$/GDScript/RootDescriptor']
    if len(roots) != 1:
        raise UnsupportedScenarioLayoutError('Bruderkrieg script has no unique root export')
    root = graph['objects'][roots[0]]
    for revision, object_id, class_name in (
            ('201602', 282, 'TGDDescriptorLaunchEffetStandard'),
            ('210942', 284, 'TGDDescriptorLaunchEffetMap')):
        if roots[0] == object_id and root['class'] == class_name:
            return revision
    raise UnsupportedScenarioLayoutError(
        f'Unsupported Bruderkrieg script root: object {roots[0]}, {root["class"]}')


def script_object_id(graph, old_id, expected_class):
    """Resolve a verified 201602 script position in either source graph."""
    revision = script_revision(graph)
    if revision == '201602':
        object_id = old_id
    elif old_id in (282, 283, 284, 285, 286, 287):
        object_id = old_id + 2
    elif old_id >= 288:
        object_id = old_id + 3
    else:
        raise UnsupportedScenarioLayoutError(f'Unmapped 210942 script object: {old_id}')
    if object_id >= len(graph['objects']) or graph['objects'][object_id]['class'] != expected_class:
        raise UnsupportedScenarioLayoutError(
            f'Unexpected {revision} script object {old_id} at {object_id}: '
            f'expected {expected_class}')
    return object_id


def pinned_script_object_id(graph, old_id):
    try:
        expected_class = PINNED_SCRIPT_CLASSES[old_id]
    except KeyError as error:
        raise UnsupportedScenarioLayoutError(f'Unpinned Bruderkrieg script object: {old_id}') from error
    if script_revision(graph) == '210942' and old_id == 282:
        expected_class = 'TGDDescriptorLaunchEffetMap'
    return script_object_id(graph, old_id, expected_class)


def tag_guid(tag):
    """Read a pinned tag GUID from either serialized representation."""
    values = {prop['property_name']: prop['value'] for prop in tag['properties']}
    if 'GameDesignAddonId' in values:
        value = values['GameDesignAddonId']
        if value.get('type') != 'guid':
            raise UnsupportedScenarioLayoutError('Unexpected 210942 tag GUID field')
        return value['value_hex']
    names = tuple(f'GUID{index}' for index in range(1, 5))
    if not all(name in values and values[name].get('type') == 'int32' for name in names):
        raise UnsupportedScenarioLayoutError('Unexpected 201602 tag GUID fields')
    return struct.pack('>4i', *(values[name]['value'] for name in names)).hex()


def set_tag_guid(tag, guid_hex):
    raw = bytes.fromhex(guid_hex)
    if len(raw) != 16:
        raise ValueError('Strategic tag GUID must have 16 bytes')
    values = {prop['property_name']: prop['value'] for prop in tag['properties']}
    if 'GameDesignAddonId' in values:
        if values['GameDesignAddonId'].get('type') != 'guid':
            raise UnsupportedScenarioLayoutError('Unexpected 210942 tag GUID field')
        values['GameDesignAddonId']['value_hex'] = guid_hex
    else:
        names = tuple(f'GUID{index}' for index in range(1, 5))
        if not all(name in values and values[name].get('type') == 'int32' for name in names):
            raise UnsupportedScenarioLayoutError('Unexpected 201602 tag GUID fields')
        for name, word in zip(names, struct.unpack('>4i', raw)):
            values[name]['value'] = word
