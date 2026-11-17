"""Back up obsolete AGF map graphs left in WARNO's generated NDF directory."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

from warno_ag.cndf import decode


LEGACY_KINDS = ('MapConstante', 'MapDefinition', 'MapLoader', 'MapTextures')
CURRENT_KINDS = ('MapConstante', 'MapDefinition', 'MapLoader')


def _map_name(raw, class_name):
    _, graph = decode(raw)
    names = [prop['value'].get('value') for obj in graph['objects']
             if obj['class'] == class_name for prop in obj['properties']
             if prop['property_name'] == 'Name']
    if len(names) != 1:
        raise ValueError('Generated map identity is missing or ambiguous')
    return names[0]


def clean(game, levelbuild, backup, map_names):
    game, levelbuild, backup = (Path(path).resolve()
                                for path in (game, levelbuild, backup))
    root = game / 'Gen/NDF/Maps'
    names = tuple(map_names)
    if (not root.is_dir() or not levelbuild.is_dir() or not names
            or len(set(names)) != len(names)
            or any(re.fullmatch(r'AGF_[A-Za-z0-9_]+', name) is None for name in names)
            or backup.is_relative_to(root) or backup.is_relative_to(levelbuild)):
        raise ValueError('Select the game Gen directory, LevelBuild directory, and unique AGF map names')
    selected = []
    for name in names:
        if not (levelbuild / name).is_dir():
            raise ValueError('Selected AGF LevelBuild map is missing: ' + name)
        current = [root / name / (kind + suffix)
                   for kind in CURRENT_KINDS for suffix in ('.txn', '.txn.tag', '.dbg')]
        if any(not path.is_file() or path.is_symlink() or not path.stat().st_size
               for path in current):
            raise ValueError('Current transaction output is incomplete: ' + name)
        if _map_name((root / name / 'MapDefinition.txn').read_bytes(), 'TMapDefinition') != name:
            raise ValueError('Current transaction map identity differs: ' + name)
        legacy = [root / kind / (name + suffix)
                  for kind in LEGACY_KINDS for suffix in ('.ndfbin', '.tag')]
        if any(path.is_symlink() or path.exists() and not path.is_file()
               for path in legacy):
            raise ValueError('Legacy map output is not a regular file: ' + name)
        definition = root / 'MapDefinition' / (name + '.ndfbin')
        if definition.is_file() and _map_name(definition.read_bytes(), 'TMapLoadInfo') != name:
            raise ValueError('Legacy map identity differs: ' + name)
        selected.extend(path for path in legacy if path.is_file())
    if not selected:
        return {'maps_checked': len(names), 'files_removed': 0, 'backup': None}
    if backup.exists():
        raise FileExistsError('Choose a new backup directory: ' + str(backup))
    backup.mkdir(parents=True)
    records = []
    for path in selected:
        relative = path.relative_to(root)
        target = backup / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError('Legacy map backup differs from source: ' + str(path))
        records.append({'path': relative.as_posix(), 'sha256': digest})
    (backup / 'cleanup.json').write_text(json.dumps({'maps': list(names), 'files': records},
                                                     indent=2) + '\n', encoding='utf-8')
    for path in selected:
        path.unlink()
    return {'maps_checked': len(names), 'files_removed': len(selected), 'backup': str(backup)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', required=True)
    parser.add_argument('--levelbuild', required=True)
    parser.add_argument('--backup', required=True)
    parser.add_argument('--map', action='append', dest='maps', required=True)
    args = parser.parse_args()
    print(json.dumps(clean(args.game, args.levelbuild, args.backup, args.maps), indent=2))


if __name__ == '__main__':
    main()
