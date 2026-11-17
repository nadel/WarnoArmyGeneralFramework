"""Resolve the script and tag encoding recorded by a native source snapshot."""
import json
from pathlib import Path
import re

from .storage import safe_child, sha256


def captured_script_path(manifest, snapshot, scenario):
    snapshot = Path(snapshot)
    projection_path = safe_child(snapshot, manifest['projection_file'])
    raw = projection_path.read_bytes()
    if sha256(raw) != manifest['projection_sha256']:
        raise ValueError('Native source projection changed')
    projection = json.loads(raw)
    script = projection.get('script', {})
    if projection.get('scenario') != scenario or not isinstance(script.get('path'), str):
        raise ValueError('Native source has no matching script path')
    matches = [row for row in manifest['resources']
               if row['scope'] == 'scenario_definition' and row['path'] == script['path']]
    if len(matches) != 1 or matches[0]['sha256'] != script.get('sha256'):
        raise ValueError('Native source script differs from its projection')
    return script['path']


def target_script_path(source_path, source, target):
    if source_path not in (f'NDF/Scenarios/GDScript/{source}.ndfbin',
                           f'NDF/Scenarios/{source}/GDScript.txn'):
        raise ValueError('Unsupported native script resource path: ' + source_path)
    return source_path.replace(source, target)


def tag_guid(obj):
    from .bruderkrieg_script_layout import tag_guid as read_guid

    return read_guid(obj)


def maybe_tag_guid(obj):
    try:
        return tag_guid(obj)
    except ValueError:
        return None


def add_tag_guid(editor, obj, guid, source_script):
    if not isinstance(guid, str) or re.fullmatch(r'[0-9a-f]{32}', guid) is None:
        raise ValueError('Native tag requires a lowercase 16-byte GUID')
    if source_script.endswith('.txn'):
        editor.set_scalar(obj, 'GameDesignAddonId', guid, kind='guid')
    elif source_script.endswith('.ndfbin'):
        import struct

        for number, word in enumerate(struct.unpack('>4i', bytes.fromhex(guid)), 1):
            editor.set_scalar(obj, f'GUID{number}', word, kind='int32')
    else:
        raise ValueError('Unsupported native script resource path: ' + source_script)
