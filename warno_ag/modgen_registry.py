"""Locate the one official ModGen localisation registry in a candidate."""
from pathlib import Path
import re


def authored_build_name(root):
    path = authored_registry_path(root)
    return path.stem if path.suffix == '.ndfbin' else path.parent.name


def authored_registry_path(root):
    root = Path(root).resolve()
    folder = root / 'Gen/NDF/Localisation'
    name = r'WarnoAGF[A-Za-z0-9_]*Build[A-Za-z0-9_]*'
    matches = ([path for path in folder.glob('*.ndfbin')
                if re.fullmatch(name, path.stem)] +
               [path for path in folder.glob('*/DicoDef.txn')
                if re.fullmatch(name, path.parent.name)])
    if len(matches) != 1:
        raise ValueError('Expected exactly one official AGF ModGen localisation registry')
    return matches[0]
