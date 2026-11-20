import os
from pathlib import Path
import unittest

from warno_ag.archives import read_directory
from warno_ag.authoring import compile_campaign
from warno_ag.bruderkrieg import (
    DEFAULT_CONFIG, authored_script_contract, build_authored_details,
    compile_authored_definition,
)
from warno_ag.bruderkrieg_script_layout import set_tag_guid
from warno_ag.campaign_identity import (
    campaign_identity, definition_identity_contract, isolate_definition_identity,
)
from warno_ag.cndf import decode
from warno_ag.current_campaign import GAME_DATA, _dictionary_keys, build_current_definition
from warno_ag.game_paths import compatibility_root
from warno_ag.map_registration import validate_script_map_positions


ROOT = Path(__file__).resolve().parents[1]


def payloads(raw):
    header, entries, _ = read_directory(raw)
    return {entry.path: raw[header.file_offset + entry.offset:
                            header.file_offset + entry.offset + entry.size]
            for entry in entries}


class AuthoredCompactionLayoutTests(unittest.TestCase):
    def test_both_release_layouts_match_their_authored_reference(self):
        game = os.environ.get('WARNO_GAME_ROOT')
        if not game:
            self.skipTest('Set WARNO_GAME_ROOT to test installed Definition archives')
        localisation = compatibility_root() / 'Gen/Localisation/Localisation'
        if not localisation.is_dir():
            self.skipTest('Prepare the compatibility dictionaries')
        source = ROOT / 'campaigns/abkhazia_test'
        compiled, _ = compile_campaign(source, source / 'profile.yaml')
        scenario = campaign_identity(compiled)['scenario']
        keys = _dictionary_keys(localisation)
        details, _ = build_authored_details(compiled)
        level_design = payloads(details)['out/LevelDesign.ndfbin']

        for revision in ('201602', '210942', '212400'):
            with self.subTest(revision=revision):
                source_archive = (GAME_DATA / revision / 'Scenarios' /
                                  'CampagneStrat_Bruderkrieg_Definition.dat')
                prototype, _ = build_current_definition(source_archive, DEFAULT_CONFIG, keys)
                definition, report = compile_authored_definition(prototype, compiled)
                self.assertGreater(report['compaction']['removed_objects'], 0)
                definition = isolate_definition_identity(definition, compiled)
                definition_identity_contract(definition, compiled)
                path = (f'NDF/Scenarios/GDScript/{scenario}.ndfbin'
                        if revision == '201602' else
                        f'NDF/Scenarios/{scenario}/GDScript.txn')
                script = payloads(definition)[path]
                _, graph = decode(script)
                semantic = authored_script_contract(script, compiled)
                self.assertEqual(semantic['release_compaction']['objects'],
                                 len(graph['objects']))
                self.assertEqual(semantic['release_compaction']['imports'],
                                 len(graph['imports']))
                for obj in graph['objects']:
                    if obj['class'] == 'TGDDescriptorGereObjectif':
                        self.assertNotIn('Position', {prop['property_name']
                                                      for prop in obj['properties']})
                self.assertNotIn('$/GDScript/GdItems/CircularZones/lance_Attaque_pacte',
                                 graph['exports'].values())
                validate_script_map_positions(graph, level_design)
                position = next(obj for obj in graph['objects']
                                if obj['class'] == 'TGDTagPosition')
                missing = '94c5a8c9f738bb1dedf4d8235d91ecca'
                set_tag_guid(position, missing)
                with self.assertRaisesRegex(ValueError, missing):
                    validate_script_map_positions(graph, level_design)


if __name__ == '__main__':
    unittest.main()
