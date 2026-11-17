"""Locate the NDF graphs produced by the selected official ModGen run."""
from pathlib import Path


GRAPH_STEMS = (
    'GFX/Pawn', 'GFX/Deck', 'GFX/Division', 'GFX/Depiction',
    'UI/BattleOrder', 'UI/Components',
)


def graph_path(gen, stem):
    if stem not in GRAPH_STEMS:
        raise ValueError('Unknown generated NDF graph: ' + stem)
    root = Path(gen).resolve() / 'NDF'
    matches = [root / (stem + suffix) for suffix in ('.ndfbin', '.txn')
               if (root / (stem + suffix)).is_file()]
    if len(matches) != 1:
        raise ValueError('Expected one generated NDF graph: ' + stem)
    return matches[0]


def generated_layout(gen):
    """Require one complete graph layout, including the new transaction companions."""
    from .modgen_registry import authored_build_name, authored_registry_path
    paths = [graph_path(gen, stem) for stem in GRAPH_STEMS]
    suffixes = {path.suffix for path in paths}
    if len(suffixes) != 1:
        raise ValueError('Generated NDF graphs mix .ndfbin and .txn layouts')
    suffix, = suffixes
    gen = Path(gen).resolve()
    registry = authored_registry_path(gen.parent)
    name = authored_build_name(gen.parent)
    resource_pack = (gen / 'NDF/ResourcePacks' / name /
                     'ResourcePackDefinition.txn' if suffix == '.txn' else
                     gen / 'NDF/ResourcePacks' / (name + '.ndfbin'))
    if registry.suffix != suffix or not resource_pack.is_file():
        raise ValueError('Generated localisation and resource-pack layout differs from NDF graphs')
    if suffix == '.txn':
        for path in (*paths, registry, resource_pack):
            if not path.with_suffix('.txn.tag').is_file() or not path.with_suffix('.dbg').is_file():
                raise ValueError('Generated transaction lacks a companion: ' + str(path))
    return suffix
