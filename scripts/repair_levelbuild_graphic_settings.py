"""Repair the framework's old generated map graphics source after WARNO 211352."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from warno_ag.strategic_map_source import BRICO_GRASS_CURRENT, BRICO_GRASS_OLD


OLD_WINDOWS_SHA256 = '19015c04089d62554612af650ac273fca9afbb609979e6a42a341ae6768bcfe2'


def repair(root, backup):
    root, backup = Path(root).resolve(), Path(backup).resolve()
    if not root.is_dir() or backup.exists() or backup.is_relative_to(root):
        raise ValueError('Select an existing LevelBuild directory and a new backup outside it')
    old = BRICO_GRASS_OLD.encode('ascii')
    new = BRICO_GRASS_CURRENT.encode('ascii')
    changes = []
    for path in sorted(root.glob('*/GraphicSettings.ndf')):
        raw = path.read_bytes()
        if old not in raw:
            continue
        if raw.count(old) != 1 or hashlib.sha256(raw).hexdigest() != OLD_WINDOWS_SHA256:
            raise ValueError('Refusing to change nonstandard map graphics source: ' + str(path))
        changes.append((path, raw, raw.replace(old, new)))
    if not changes:
        return {'updated': 0, 'backup': None, 'maps': []}
    backup.mkdir(parents=True)
    for path, raw, _ in changes:
        target = backup / path.parent.name / path.name
        target.parent.mkdir()
        target.write_bytes(raw)
    rows = []
    for path, raw, replacement in changes:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.GraphicSettings-',
                                         suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(replacement)
        try:
            os.chmod(temporary, path.stat().st_mode)
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()
        rows.append({'map': path.parent.name, 'source': str(path),
                     'old_sha256': hashlib.sha256(raw).hexdigest(),
                     'new_sha256': hashlib.sha256(replacement).hexdigest()})
    (backup / 'repair.json').write_text(json.dumps({'maps': rows}, indent=2) + '\n',
                                        encoding='utf-8')
    return {'updated': len(rows), 'backup': str(backup), 'maps': [row['map'] for row in rows]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, help='WARNO Saved Games LevelBuild directory')
    parser.add_argument('--backup', required=True, help='New backup directory')
    args = parser.parse_args()
    print(json.dumps(repair(args.root, args.backup), indent=2))


if __name__ == '__main__':
    main()
