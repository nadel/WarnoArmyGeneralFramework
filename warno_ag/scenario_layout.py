"""Pinned Bruderkrieg Definition layouts observed in installed WARNO builds."""
from dataclasses import dataclass
import hashlib

from .archives import revision_key


SCENARIO = 'CampagneStrat_Bruderkrieg'
ROOT_MAP = '_2x2_CampagneStrat_2'
GRAPH_KINDS = ('GDScript', 'MapConfiguration', 'ScenarioInfo', 'ScenarioLoader', 'Trophy')

# Counts identify the classes that callers use to enter each logical graph.
GRAPH_CLASSES = {
    '201602': {
        'GDScript': {'TGDDescriptorLaunchEffetStandard': 1},
        'MapConfiguration': {'TStrategicMapInfo': 1},
        'ScenarioInfo': {'TScenarioLoadInfo': 1},
        'ScenarioLoader': {'TClusterMountAdditionalDatapack': 1},
        'Trophy': {'TTrophy': 2},
    },
    '210942': {
        'GDScript': {'TGDDescriptorLaunchEffetMap': 1},
        'MapConfiguration': {'TStrategicMapInfo': 1},
        'ScenarioInfo': {'TScenarioDefinition': 1, 'TClusterLoadTransaction': 2},
        'ScenarioLoader': {'TClusterMountAdditionalDatapack': 1, 'TClusterLoadTransaction': 4},
        'Trophy': {'TTrophy': 2},
    },
    '212400': {
        'GDScript': {'TGDDescriptorLaunchEffetMap': 1},
        'MapConfiguration': {'TStrategicMapInfo': 1},
        'ScenarioInfo': {'TScenarioDefinition': 1, 'TClusterLoadTransaction': 2},
        'ScenarioLoader': {'TClusterMountAdditionalDatapack': 1, 'TClusterLoadTransaction': 3},
        'Trophy': {'TTrophy': 2},
    },
}


class UnsupportedScenarioLayoutError(ValueError):
    """The selected source Definition has no verified compatibility contract."""


def require_direct_transaction_load(graph, base_name):
    """Require a bundled transaction to be loaded without source generation."""
    transactions = [obj for obj in graph['objects'] if obj['class'] == 'TNDFTransaction'
                    and any(prop['property_name'] == 'BaseName' and
                            prop['value'].get('value') == base_name for prop in obj['properties'])]
    if len(transactions) != 1:
        raise ValueError('Expected one bundled scenario transaction: ' + base_name)
    transaction, = transactions
    references = []
    for obj in graph['objects']:
        for prop in obj['properties']:
            if obj['class'] == 'TClusterLoadTransaction' and prop['property_name'] == 'Transaction':
                if prop['value'].get('object_id') == transaction['id']:
                    references.append(obj)
            elif obj['class'] == 'TClusterNdfTransactions' and prop['property_name'] == 'Transactions':
                if any(item.get('object_id') == transaction['id']
                       for item in prop['value'].get('items', [])):
                    raise ValueError('Scenario still generates a bundled transaction: ' + base_name)
    if len(references) != 1:
        raise ValueError('Scenario lacks a direct transaction load: ' + base_name)
    return transaction


@dataclass(frozen=True)
class ScenarioLayout:
    """Paths and entry classes for one verified Bruderkrieg Definition revision."""

    revision: str

    def __post_init__(self):
        if self.revision not in GRAPH_CLASSES:
            raise UnsupportedScenarioLayoutError(
                f'Unsupported Bruderkrieg Definition layout revision: {self.revision}')

    def resource_path(self, kind, companion=None):
        if kind not in GRAPH_KINDS:
            raise ValueError(f'Unknown logical scenario resource: {kind}')
        suffixes = ('ndfbin', 'tag') if self.revision == '201602' else ('txn', 'txn.tag', 'dbg')
        if companion is not None and companion not in suffixes[1:]:
            raise ValueError(f'Unknown {self.revision} scenario companion: {companion}')
        suffix = companion or suffixes[0]
        if self.revision == '201602':
            return f'NDF/Scenarios/{kind}/{SCENARIO}.{suffix}'
        stem = 'TrophyDef' if kind == 'Trophy' else kind
        return f'NDF/Scenarios/{SCENARIO}/{stem}.{suffix}'

    def expected_classes(self, kind):
        if kind not in GRAPH_KINDS:
            raise ValueError(f'Unknown logical scenario resource: {kind}')
        return GRAPH_CLASSES[self.revision][kind].copy()

    def validate_graph(self, kind, graph):
        """Reject a decoded graph missing a required entry class."""
        from collections import Counter

        counts = Counter(obj['class'] for obj in graph['objects'])
        expected = self.expected_classes(kind)
        mismatches = {name: (expected_count, counts[name])
                      for name, expected_count in expected.items()
                      if counts[name] != expected_count}
        if mismatches:
            raise UnsupportedScenarioLayoutError(
                f'Unexpected {self.revision} {kind} graph classes at {self.resource_path(kind)}: '
                f'{mismatches}')
        return graph

    def read_graph(self, resources, kind):
        """Decode a logical graph from its physical resource path."""
        from .cndf import decode

        path = self.resource_path(kind)
        resource = resources.require(path)
        _, graph = decode(resource.read(), f'{resource.archive}:{path}')
        return self.validate_graph(kind, graph)


def _paths(revision):
    layout = ScenarioLayout(revision)
    companions = ('tag',) if revision == '201602' else ('txn.tag', 'dbg')
    return frozenset(layout.resource_path(kind, companion)
                     for kind in GRAPH_KINDS for companion in (None, *companions))


SUPPORTED_DEFINITIONS = {
    '201602': ('5e872980e8a817346f8e66729624e6f80a6186b189b77b296515f937407c7999', _paths('201602')),
    '210942': ('03377d78686ccfedc314260a4de5e3fef0860851019936b313b3c03197c815d4', _paths('210942')),
    # The 211352 hotfix repackages the same 15-resource Definition byte for byte.
    '211352': ('03377d78686ccfedc314260a4de5e3fef0860851019936b313b3c03197c815d4', _paths('210942')),
    # The 212400 hotfix drops the IAStrategic transaction from ScenarioInfo/ScenarioLoader
    # while keeping GDScript, MapConfiguration, and TrophyDef byte for byte.
    '212400': ('9228cc22dd74566bbce3a6ef06c28caae29fcb8d917ee97e9a017a17b4e42920', _paths('212400')),
}


def bruderkrieg_layout(resources, data_root):
    """Return paths and class checks for a verified Definition archive."""
    revision = bruderkrieg_definition_layout(resources, data_root)
    return ScenarioLayout('210942' if revision == '211352' else revision)


def bruderkrieg_source(resources, data_root):
    """Read and verify the identity and map of the selected Definition."""
    layout = bruderkrieg_layout(resources, data_root)
    info_graph = layout.read_graph(resources, 'ScenarioInfo')
    config_graph = layout.read_graph(resources, 'MapConfiguration')
    identity_class = 'TScenarioLoadInfo' if layout.revision == '201602' else 'TScenarioDefinition'
    info, = (obj for obj in info_graph['objects'] if obj['class'] == identity_class)
    config, = (obj for obj in config_graph['objects'] if obj['class'] == 'TStrategicMapInfo')

    def value(obj, name):
        matches = [prop['value'] for prop in obj['properties'] if prop['property_name'] == name]
        if len(matches) != 1:
            raise UnsupportedScenarioLayoutError(
                f'Unexpected {layout.revision} source identity: {obj["class"]}.{name}')
        return matches[0].get('value', matches[0].get('value_hex'))

    guid = value(info, 'GUID')
    map_name = value(info, 'RootDatapackName')
    if (value(info, 'Name') != SCENARIO or value(info, 'Path') != SCENARIO
            or guid != value(config, 'GUID') or map_name != ROOT_MAP):
        raise UnsupportedScenarioLayoutError(
            f'Unexpected {layout.revision} Bruderkrieg scenario identity or root map')
    archive = resources.require(layout.resource_path('ScenarioInfo')).archive
    for kind, graph in (('ScenarioInfo', info_graph), ('MapConfiguration', config_graph)):
        path = layout.resource_path(kind)
        if graph['source'] != f'{archive}:{path}' or resources.require(path).archive != archive:
            raise UnsupportedScenarioLayoutError(
                f'Unexpected {layout.revision} {kind} resource provenance')
    return {'layout': layout, 'info_graph': info_graph, 'config_graph': config_graph,
            'info': info, 'config': config, 'map_name': map_name, 'guid': guid,
            'archive': archive,
            'source_revision': '/'.join(map(str, revision_key(archive, data_root)))}


def bruderkrieg_definition_layout(resources, data_root):
    """Return the verified layout name, or reject the selected archive."""
    entries = resources.entries
    archives = {entry.archive for entry in entries}
    if len(archives) != 1:
        raise UnsupportedScenarioLayoutError('Unsupported Bruderkrieg Definition layout: expected one complete archive')
    archive, = archives
    revision = revision_key(archive, data_root)
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    for name, (expected_hash, expected_paths) in SUPPORTED_DEFINITIONS.items():
        if revision == (int(name),) and digest == expected_hash:
            if (frozenset(resources.paths) != expected_paths
                    or any(entry.edat_version != 3 for entry in entries)):
                raise UnsupportedScenarioLayoutError(
                    f'Unsupported Bruderkrieg Definition layout in {archive}: '
                    f'{name} archive has unexpected resources or EDAT version')
            return name
    observed = '/'.join(map(str, revision)) or 'unversioned'
    raise UnsupportedScenarioLayoutError(
        f'Unsupported Bruderkrieg Definition layout in {archive}: '
        f'revision {observed}, SHA-256 {digest}; supported revisions are '
        f'{", ".join(SUPPORTED_DEFINITIONS)} '
        'with their pinned Definition hashes')
