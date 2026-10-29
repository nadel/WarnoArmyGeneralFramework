"""Per-campaign release numbering shared by the editor and build scripts."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile

import yaml


DEFAULT = {'major': 0, 'minor': 1, 'build': 0}
FILENAME = 'version.yaml'


def validate_version(value):
    if (not isinstance(value, dict) or set(value) != set(DEFAULT)
            or any(type(value[key]) is not int or value[key] < 0 for key in DEFAULT)
            or value['major'] > 2146 or value['minor'] > 999
            or value['build'] > 999):
        raise ValueError('version.yaml needs major 0–2146, minor 0–999 and build 000–999.')
    return value


def read_version(folder):
    path = Path(folder) / FILENAME
    return validate_version(yaml.safe_load(path.read_text(encoding='utf-8'))) if path.is_file() else dict(DEFAULT)


def format_version(value):
    value = validate_version(value)
    return f"{value['major']}.{value['minor']}.{value['build']:03d}"


def native_version(value):
    """WARNO's integer mod version; 0.1.001 appears as v1001."""
    value = validate_version(value)
    return value['major'] * 1_000_000 + value['minor'] * 1000 + value['build']


def reserve_next_build(folder):
    """Reserve a distinct build before compilation; failed builds retain their number."""
    folder = Path(folder).resolve()
    lock = folder / '.version.lock'
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as error:
        raise ValueError('Another build is reserving a version; retry shortly.') from error
    os.close(descriptor)
    try:
        version = read_version(folder)
        if version['build'] == 999:
            raise ValueError('Build 999 reached; change major or minor in the identity editor.')
        version['build'] += 1
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=folder,
                                         prefix='.version-', suffix='.yaml', delete=False) as stream:
            temporary = Path(stream.name)
            yaml.safe_dump(version, stream, sort_keys=False)
        try:
            os.replace(temporary, folder / FILENAME)
        finally:
            temporary.unlink(missing_ok=True)
        return format_version(version)
    finally:
        lock.unlink()
