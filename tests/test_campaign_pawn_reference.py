"""Build-specific pawn joins and publication, without running WARNO or ModGen."""
import copy
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from scripts import export_campaign_pawn_reference as exporter
from warno_ag.full_campaign import _pack_trad
from warno_ag.generated_ndf import GRAPH_STEMS
from warno_ag.label_tokens import label_token_key


UNIT = str(uuid.UUID(int=1))
TRANSPORT = str(uuid.UUID(int=2))
PAWN = str(uuid.UUID(int=3))
AIRFIELD = str(uuid.UUID(int=4))
DIVISION = str(uuid.UUID(int=5))


def obj(**values):
    return {'properties': [{'property_name': key, 'value': value} for key, value in values.items()]}


def value(text):
    return {'value': text}


def refs(*indices):
    return {'items': [{'type': 'obj_ref', 'object_id': index} for index in indices]}


class CampaignPawnReferenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.build = self.root / 'build output'
        self.workspace = self.root / 'compiler workspace'
        self.workspace.mkdir()
        self.config = self.build / 'build/package/compiled/campaign.compiled.json'
        self.candidate = self.build / 'build/package/candidate'
        self.compiled = {
            'campaign': {'id': 'test_campaign', 'title': {'en': 'Test campaign'}},
            'battalions': [{'id': 'battalion', 'side': 'pact', 'unit_export': 'Pawn',
                'definition': {'strategic': {'type': 'armor'}},
                'oob': {'localized_name': {'en': 'Built battalion'}, 'country': 'SOV',
                        'deck_export': 'Deck', 'deck_id': 'built-deck'}}],
            'aviation': {'airfields': [{'id': 'airfield', 'side': 'nato', 'country': 'US',
                                       'name': {'en': 'Built airfield'}, 'unit_export': 'Airfield'}]}}
        self.config.parent.mkdir(parents=True)
        exporter.write_json(self.config, self.compiled)
        deck_module = obj(DeckIdentifier=value('built-deck'))
        deck_module['class'] = 'TDeckModuleDescriptor'
        self.graphs = {
            'Pawn': {'exports': {'0': 'GFX/Pawn', '1': 'GFX/Airfield'}, 'objects': [
                obj(DescriptorId={'value_hex': uuid.UUID(PAWN).hex}, ModulesDescriptors=refs(2, 3)),
                obj(DescriptorId={'value_hex': uuid.UUID(AIRFIELD).hex}, ModulesDescriptors=refs()),
                deck_module,
                {**obj(BackgroundTexture={'object_id': 4}),
                 'class': 'TStrategicLabelModuleDescriptor'},
                obj(Values={'items': [value('Texture_STRATEGIC_RTS_H_Armor'),
                                      value('Texture_STRATEGIC_Armor')]})]},
            'Deck': {'exports': {'0': 'GFX/Deck'}, 'objects': [
                obj(DeckIdentifier=value('built-deck'), DeckDivision=value('GFX/Division'),
                    DeckPackList=refs(1, 2), DeckCombatGroupList=refs(3)),
                obj(UnitDescriptor=value('GFX/Unit'), TransporterDescriptor=value('GFX/Transport'),
                    Number=value(3)),
                obj(UnitDescriptor=value('GFX/Unit'), Number=value(1)),
                obj(SmartGroupList=refs(4)),
                obj(PackIndexUnitNumberList={'items': [
                    {'key': value(0), 'value': value(1)}, {'key': value(1), 'value': value(1)}]})]},
            'Division': {'exports': {'0': 'GFX/Division'}, 'objects': [
                obj(DescriptorId={'value_hex': uuid.UUID(DIVISION).hex})]}}
        for name in self.graphs:
            path = self.candidate / ('Gen/NDF/GFX/' + name + '.ndfbin')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
        for stem in ('GFX/Depiction', 'UI/BattleOrder', 'UI/Components'):
            path = self.candidate / ('Gen/NDF/' + stem + '.ndfbin')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'other graph')
        for relative in ('Localisation/WarnoAGFTestBuild.ndfbin',
                         'ResourcePacks/WarnoAGFTestBuild.ndfbin'):
            path = self.candidate / 'Gen/NDF' / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'registry')
        scenario = self.candidate / 'Scenarios/CampagneStrat_Test_Definition.dat'
        scenario.parent.mkdir()
        scenario.write_bytes(b'built scenario')
        for member, descriptor, guid in zip(exporter.EQUIPMENT_MEMBERS,
                                             ('Unit', 'Transport'), (UNIT, TRANSPORT)):
            path = self.workspace / member
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"export {descriptor} is TEntityDescriptor\n(\n"
                            f"DescriptorId = GUID:{{{guid}}}\nNameToken = 'UNIT'\n)\n", encoding='utf-8')
        version = self.workspace / 'GameData/System/CurrentSavingVersion.ndf'
        version.parent.mkdir(parents=True)
        version.write_text('// Default: VersionNum = 1\nVersionNum = 11\n', encoding='utf-8')
        (self.workspace / 'base.zip').write_bytes(b'compiler archive')
        exporter.write_json(self.workspace / 'agf-compiler-workspace.json',
                            {'base_zip_sha256': exporter.file_sha256(self.workspace / 'base.zip')})
        exporter.write_json(self.build / 'build/editor-package-report.json', {
            'format': 'agf-editor-public-package/v1', 'compiler_workspace': str(self.workspace),
            'game_root': str(self.root / 'game'), 'steps': {'verification': {'bundle_id': 'verified'}}})
        exporter.write_json(self.build / 'build-result.json', {'package': {'config': str(self.config)}})
        decode = patch.object(exporter, 'decode', side_effect=lambda raw: (None, self.graphs[raw.decode()]))
        decode.start()
        self.addCleanup(decode.stop)
        names = patch.object(exporter, 'equipment_names', return_value=(
            {bytes.fromhex(label_token_key('UNIT')): 'Equipment name'}, {'test-labels': 'hash'}))
        self.names_mock = names.start()
        self.addCleanup(names.stop)

    def export(self):
        metadata = exporter.export_reference(self.build)
        return json.loads(Path(metadata['path']).read_text(encoding='utf-8'))

    def use_txn_layout(self):
        ndf = self.candidate / 'Gen/NDF'
        for stem in GRAPH_STEMS:
            old = ndf / (stem + '.ndfbin')
            new = ndf / (stem + '.txn')
            old.rename(new)
            new.with_suffix('.txn.tag').write_bytes(b'tag')
            new.with_suffix('.dbg').write_bytes(b'dbg')
        for folder, name in (('Localisation', 'DicoDef'),
                             ('ResourcePacks', 'ResourcePackDefinition')):
            old = ndf / folder / 'WarnoAGFTestBuild.ndfbin'
            new = ndf / folder / 'WarnoAGFTestBuild' / (name + '.txn')
            new.parent.mkdir(parents=True)
            old.rename(new)
            new.with_suffix('.txn.tag').write_bytes(b'tag')
            new.with_suffix('.dbg').write_bytes(b'dbg')

    def geographic_world(self, *, scale=None):
        self.compiled['adapter'] = {'strategic_map': {'map_name': 'BuiltMap', 'bounds': [0, 0, 1000, 2000]}}
        exporter.write_json(self.config, self.compiled)
        georef = {'crs': 'EPSG:4326', 'bounds_wgs84': [40, 42, 42, 44],
                  'raster_origin': 'northwest', 'source_sha256': 'b' * 64}
        if scale is not None:
            georef['scale'] = scale
        world = {'format': 'agf-world-compiled-v1', 'map_name': 'BuiltMap',
                 'bounds': [0, 0, 1000, 2000], 'raster_axes': 'columns_x_rows_y',
                 'source_sha256': 'a' * 64,
                 'georeference': georef}
        world_path = self.build / 'world-source/compiled/world.compiled.json'
        exporter.write_json(world_path, world)
        exporter.write_json(self.build / 'world-source/world-source.json', {
            'format': 'agf-world-source-v1', 'map_name': 'BuiltMap',
            'compiled_world_sha256': exporter.file_sha256(world_path), 'source_inventory': {'HeightMap.png': 'c' * 64}})
        report_path = self.build / 'build/editor-package-report.json'
        report = json.loads(report_path.read_text())
        report['steps']['world_bake'] = {'map_name': 'BuiltMap', 'bake_verified': True,
                                        'prepared_source': 'missing/old-machine/world-source',
                                        'source_inventory': {'HeightMap.png': 'c' * 64}}
        exporter.write_json(report_path, report)
        return world_path

    def test_geography_comes_from_retained_matching_build_and_is_fingerprinted(self):
        self.geographic_world()
        reference = self.export()
        geography = reference['georeference']
        self.assertEqual(geography['native_bounds'], [0, 0, 1000, 2000])
        self.assertEqual(geography['bounds_wgs84'], [40, 42, 42, 44])
        self.assertEqual(geography['raster_origin'], 'northwest')
        self.assertNotIn('scale', geography)
        self.assertEqual(geography['coordinate_reference'], 'warno:CampagneStrat_Test')
        self.assertIn('world-source/compiled/world.compiled.json', reference['provenance']['captured_files'])
        self.assertEqual(reference['reference_id'], 'sha256:' + exporter.fingerprint(reference))
        self.assertEqual(self.export(), reference)

    def test_geography_scale_round_trips_fingerprints_and_rejects_invalid_values(self):
        self.geographic_world()
        legacy = self.export()
        seen_ids = {legacy['reference_id']}
        for scale in range(1, 7):
            with self.subTest(scale=scale):
                self.geographic_world(scale=scale)
                reference = self.export()
                self.assertEqual(reference['georeference']['scale'], scale)
                self.assertEqual(reference['reference_id'], 'sha256:' + exporter.fingerprint(reference))
                self.assertNotIn(reference['reference_id'], seen_ids)
                seen_ids.add(reference['reference_id'])
        for bad_scale in (0, 7, -1, 1.5, True, False, '4', None):
            with self.subTest(bad_scale=bad_scale):
                path = self.geographic_world()
                world = json.loads(path.read_text(encoding='utf-8'))
                world['georeference']['scale'] = bad_scale
                exporter.write_json(path, world)
                source_path = self.build / 'world-source/world-source.json'
                source = json.loads(source_path.read_text(encoding='utf-8'))
                source['compiled_world_sha256'] = exporter.file_sha256(path)
                exporter.write_json(source_path, source)
                with self.assertRaises(ValueError):
                    self.export()

    def test_changed_or_mismatched_geography_cannot_replace_a_reference(self):
        path = self.geographic_world()
        self.export()
        before = (self.build / exporter.FILENAME).read_bytes()
        original = path.read_bytes()
        for field, value in (('bounds', [0, 0, 500, 1000]), ('map_name', 'AnotherMap'),
                             ('georeference', {'crs': 'unknown'})):
            with self.subTest(field=field):
                changed = json.loads(original)
                changed[field] = value
                exporter.write_json(path, changed)
                with self.assertRaisesRegex(ValueError, 'does not match'):
                    self.export()
                self.assertEqual((self.build / exporter.FILENAME).read_bytes(), before)
        path.write_bytes(original)

    def test_exports_native_identities_multiplicity_transports_and_topology(self):
        reference = self.export()
        pawn, airfield = reference['definitions']
        self.assertEqual(pawn['descriptor_guid'], PAWN)
        self.assertEqual(pawn['division_guid'], DIVISION)
        self.assertEqual(pawn['name'], 'Built battalion')
        self.assertEqual(pawn['icon'], 'Armor')
        self.assertEqual(pawn['packs'], [
            {'unit_guid': UNIT, 'transport_guid': TRANSPORT, 'quantity': 3},
            {'unit_guid': UNIT, 'transport_guid': exporter.ZERO_GUID, 'quantity': 1}])
        self.assertEqual(pawn['companies'], [[[[0, 1], [1, 1]]]])
        self.assertEqual(airfield['kind'], 'airfield')
        self.assertNotIn('packs', airfield)
        self.assertEqual(reference['equipment'][UNIT]['name'], 'Equipment name')
        self.assertEqual(reference['reference_id'], 'sha256:' + exporter.fingerprint(reference))
        output = self.build / exporter.FILENAME
        result = json.loads((self.build / 'build-result.json').read_text())
        self.assertEqual(result['pawn_reference']['sha256'], exporter.file_sha256(output))
        self.assertEqual(result['pawn_reference']['path'], str(output))
        self.assertEqual(len(reference['provenance']['captured_files']), 5)
        self.assertEqual(self.export(), reference)

    def test_transaction_graphs_are_captured_from_actual_candidate_paths(self):
        self.use_txn_layout()
        reference = self.export()
        captured = reference['provenance']['captured_files']
        for name in ('Pawn', 'Deck', 'Division'):
            path = 'build/package/candidate/Gen/NDF/GFX/' + name + '.txn'
            self.assertEqual(captured[path], exporter.file_sha256(self.build / path))
            self.assertNotIn(path.removesuffix('.txn') + '.ndfbin', captured)

    @unittest.skipIf(os.name == 'nt', 'Cross-platform build metadata case')
    def test_linux_sidecar_keeps_original_windows_build_path(self):
        result_path = self.build / 'build-result.json'
        result = json.loads(result_path.read_text(encoding='utf-8'))
        result['compiled'] = r'C:\DCS-Dev\WarnoArmyGeneralFramework\artifacts\example\compiled\campaign.compiled.json'
        exporter.write_json(result_path, result)
        metadata = exporter.export_reference(self.build)
        self.assertEqual(metadata['path'],
                         r'C:\DCS-Dev\WarnoArmyGeneralFramework\artifacts\example\campaign_pawn_reference.json')
        self.assertEqual(metadata['sha256'],
                         exporter.file_sha256(self.build / exporter.FILENAME))

    def test_rejects_mixed_or_ambiguous_generated_graphs(self):
        self.use_txn_layout()
        ndf = self.candidate / 'Gen/NDF/GFX'
        (ndf / 'Deck.txn').rename(ndf / 'Deck.ndfbin')
        with self.assertRaisesRegex(ValueError, 'mix'):
            self.export()
        (ndf / 'Deck.ndfbin').rename(ndf / 'Deck.txn')
        (ndf / 'Pawn.ndfbin').write_bytes(b'old pawn')
        with self.assertRaisesRegex(ValueError, 'Expected one generated NDF graph'):
            self.export()

    def test_changed_native_build_produces_changed_reference(self):
        first = self.export()
        new_guid = uuid.UUID(int=123).hex
        self.graphs['Pawn']['objects'][0]['properties'][0]['value']['value_hex'] = new_guid
        second = self.export()
        self.assertEqual(second['definitions'][0]['descriptor_guid'], str(uuid.UUID(hex=new_guid)))
        self.assertNotEqual(first['reference_id'], second['reference_id'])

    def test_resolved_icon_changes_reference_and_mismatched_pair_fails(self):
        first = self.export()
        icons = self.graphs['Pawn']['objects'][4]['properties'][0]['value']['items']
        icons[0]['value'] = 'Texture_STRATEGIC_RTS_H_AA'
        icons[1]['value'] = 'Texture_STRATEGIC_AA'
        second = self.export()
        self.assertEqual(second['definitions'][0]['icon'], 'AA')
        self.assertNotEqual(first['reference_id'], second['reference_id'])
        icons[0]['value'] = 'Texture_STRATEGIC_RTS_H_Armor'
        with self.assertRaisesRegex(ValueError, 'mismatched strategic icons'):
            self.export()

    def test_mismatched_deck_preserves_previously_published_reference(self):
        self.export()
        before = (self.build / exporter.FILENAME).read_bytes()
        self.graphs['Deck']['objects'][0]['properties'][0]['value']['value'] = 'wrong-deck'
        with self.assertRaisesRegex(ValueError, 'pawn-to-deck mismatch'):
            self.export()
        self.assertEqual((self.build / exporter.FILENAME).read_bytes(), before)

    def test_rejects_duplicate_native_identity_and_missing_equipment(self):
        original = copy.deepcopy(self.graphs)
        self.graphs['Pawn']['objects'][1]['properties'][0]['value']['value_hex'] = uuid.UUID(PAWN).hex
        with self.assertRaisesRegex(ValueError, 'Ambiguous built entity descriptor_guid'):
            self.export()
        self.graphs = original
        self.graphs['Deck']['objects'][1]['properties'][0]['value']['value'] = 'GFX/Missing'
        with self.assertRaisesRegex(KeyError, 'Missing'):
            self.export()

    def test_equipment_requires_unique_guids_and_marks_missing_labels(self):
        self.names_mock.return_value = ({}, {})
        reference = self.export()
        self.assertEqual(reference['equipment'][UNIT]['name'], 'Unit')
        self.assertIn('name_source', reference['equipment'][UNIT])
        path = self.workspace / exporter.EQUIPMENT_MEMBERS[1]
        path.write_text(path.read_text().replace(TRANSPORT, UNIT))
        with self.assertRaisesRegex(ValueError, 'Duplicate equipment'):
            self.export()

    def test_rejects_unverified_build_archive_mismatch_and_unknown_version(self):
        report_path = self.build / 'build/editor-package-report.json'
        original = report_path.read_bytes()
        report = json.loads(original)
        report['steps'] = {}
        exporter.write_json(report_path, report)
        with self.assertRaisesRegex(ValueError, 'successfully verified'):
            self.export()
        report_path.write_bytes(original)
        archive = self.workspace / 'base.zip'
        original_archive = archive.read_bytes()
        archive.write_bytes(b'changed archive')
        with self.assertRaisesRegex(ValueError, 'workspace receipt'):
            self.export()
        archive.write_bytes(original_archive)
        (self.workspace / 'GameData/System/CurrentSavingVersion.ndf').write_text('VersionNum = 12\n')
        with self.assertRaisesRegex(ValueError, 'serialization revision 11'):
            self.export()

    def test_cannot_overwrite_build_inputs(self):
        before = self.config.read_bytes()
        with self.assertRaisesRegex(ValueError, 'overwrite build/compiler inputs'):
            exporter.export_reference(self.build, output=self.config)
        self.assertEqual(self.config.read_bytes(), before)


class EquipmentNamesTests(unittest.TestCase):
    def test_build_dictionary_overrides_installed_labels_and_records_hashes(self):
        key = bytes.fromhex(label_token_key('UNIT'))
        base = _pack_trad({key: 'Base name'})
        cooked = _pack_trad({key: 'Build name'})
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            path = workspace / 'Gen/Localisation/Localisation/Private/UNITS-US.dic'
            path.parent.mkdir(parents=True)
            path.write_bytes(cooked)
            resources = SimpleNamespace(entries=[SimpleNamespace(
                path='Localisation/Core/UNITS-US.dic', read=lambda: base)])
            with patch.object(exporter, 'GameResources') as game:
                game.return_value.shared.return_value = resources
                names, sources = exporter.equipment_names('game', workspace)
            self.assertEqual(names[key], 'Build name')
            self.assertEqual(set(sources.values()), {exporter.sha256(base), exporter.sha256(cooked)})


if __name__ == '__main__':
    unittest.main()
