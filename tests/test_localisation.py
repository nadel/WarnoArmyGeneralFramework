import unittest
from pathlib import Path
from unittest.mock import patch

from warno_ag.localisation import compile_localisation, field, translate


class LocalisationTests(unittest.TestCase):
    def document(self, values):
        return {'schema': 1, 'source_language': 'en', 'translations': {'fr': values}}

    def test_native_language_mapping_and_legacy_compatibility(self):
        value = {'ru': 'Пример', 'en': 'Example'}
        c = {'localisation': self.document({'Example': 'Exemple', 'Body': 'Texte'})}
        self.assertEqual(field(c, value, 'RU'), value['ru'])
        self.assertEqual(field(c, value, 'FR'), 'Exemple')
        self.assertEqual(field({}, value, 'GER'), 'Example')
        self.assertEqual(translate(c, 'Example\n\nBody', 'FR'), 'Exemple\n\nTexte')

    def test_declared_locale_never_silently_falls_back(self):
        c = {'localisation': self.document({'Example': 'Exemple'})}
        with self.assertRaisesRegex(ValueError, 'Missing fr'):
            translate(c, 'Missing', 'FR')

    def test_authored_campaign_uses_placeholders_with_or_without_a_legacy_table(self):
        from warno_ag.bruderkrieg import authored_text, authored_text_key
        from warno_ag.localisation import NATIVE_LOCALES, campaign_text

        name = campaign_text({'en': 'Damascus'}, 'flag.name')
        compiled = {
            'campaign': {'id': 'example', 'score_to_win': 20, 'victory': {
                'nato_capture': 'damascus', 'pact_capture': 'damascus', 'time_limit': 'nato'}},
            'map': {'flags': [{'id': 'damascus', 'name': name}], 'labels': []},
            'adapter': {}, 'events': [],
        }
        old_table = self.document({'Damascus': 'Damas'})
        key = authored_text_key('example', 'victory', 'pact')
        frozen = authored_text_key('example', 'frozen', 'countdown')
        empty = authored_text_key('example', 'frozen', 'empty')
        for document in (None, old_table):
            compiled['localisation'] = compile_localisation(document, compiled)
            for bank, language in NATIVE_LOCALES.items():
                with self.subTest(bank=bank, has_legacy_table=document is not None):
                    text = authored_text(compiled, bank)
                    self.assertEqual(text[key], 'PACT: capture Damascus' if language == 'en' else 'NA')
                    self.assertEqual(text[frozen], 'Available in %1 turn(s)' if language == 'en' else 'NA %1')
                    self.assertEqual(text[empty], '')
                    self.assertEqual(field(compiled, {'en': '#US #SOV Briefing', 'ru': 'Old text'}, bank),
                                     '#US #SOV Briefing' if language == 'en' else 'NA #US #SOV')

    def test_bad_placeholder_and_markup_are_rejected_before_compilation(self):
        for source, target, error in (
            ('Locked for %1 turns', 'Bloqué', 'placeholder'),
            ('{#US} Attack', 'Attaque', 'coalition markup'),
        ):
            with self.assertRaisesRegex(ValueError, error):
                compile_localisation({'schema': 1, 'source_language': 'en',
                                      'translations': {'en': {source: target}}}, {})

    def test_unknown_language_and_empty_text_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'language/table'):
            compile_localisation({'schema': 1, 'source_language': 'en',
                                  'translations': {'unknown': {}}}, {})
        with self.assertRaisesRegex(ValueError, 'translation entry'):
            compile_localisation({'schema': 1, 'source_language': 'en',
                                  'translations': {'en': {'Example': ''}}}, {})

    def test_capture_victory_text_uses_configured_objective_names(self):
        from warno_ag.bruderkrieg import _victory_text
        compiled = {
            'campaign': {'score_to_win': 170, 'victory': {
                'nato_capture': 'red_town', 'pact_capture': 'blue_town', 'time_limit': 'pact'}},
            'map': {'flags': [
                {'id': 'red_town', 'name': {'en': 'Red town 1', 'ru': 'Город красных 1'}},
                {'id': 'blue_town', 'name': {'en': 'Blue town', 'ru': 'Город синих'}},
            ]},
        }
        self.assertEqual(_victory_text(compiled, 'en', 'nato'), 'NATO: capture Red town 1')
        self.assertEqual(_victory_text(compiled, 'en', 'pact'), 'PACT: hold Red town 1')
        self.assertEqual(_victory_text(compiled, 'ru', 'pact'), 'ОВД: удержать Город красных 1')
        compiled['campaign']['victory']['time_limit'] = 'nato'
        self.assertEqual(_victory_text(compiled, 'en', 'pact'), 'PACT: capture Blue town')

    def test_oob_contract_checks_localized_company_and_platoon_names(self):
        from warno_ag.bruderkrieg import authored_oob_contract
        company_key, platoon_key = '0102030405060708', '1112131415161718'
        def prop(name, value):
            return {'property_name': name, 'value': value}
        graph = {'exports': {0: '$/GFX/Deck/Descriptor_Test'}, 'objects': [
            {'properties': [prop('DeckPackList', {'items': []}),
                            prop('DeckCombatGroupList', {'items': [{'object_id': 1}]})]},
            {'properties': [prop('Name', {'value_hex': company_key}),
                            prop('SmartGroupList', {'items': [{'object_id': 2}]})]},
            {'properties': [prop('Name', {'value_hex': platoon_key}),
                            prop('PackIndexUnitNumberList', {'items': []})]},
        ]}
        platoon = {'name': 'Base platoon', 'localized_name': {'ru': 'NA', 'en': 'Platoon'}, 'packs': []}
        company = {'name': 'Base company', 'localized_name': {'ru': 'NA', 'en': 'Company'}, 'platoons': [platoon]}
        compiled = {'battalions': [{'id': 'test', 'oob': {
            'deck_export': 'Descriptor_Test', 'companies': [company]}}]}
        texts = {bytes.fromhex(company_key): 'NA', bytes.fromhex(platoon_key): 'NA'}
        with patch.object(Path, 'read_bytes', return_value=b''), \
                patch('warno_ag.generated_ndf.graph_path', return_value=Path('Deck.txn')), \
                patch('warno_ag.bruderkrieg.decode', return_value=(None, graph)), \
                patch('warno_ag.bruderkrieg.authored_build_name', return_value='TestBuild'), \
                patch('warno_ag.bruderkrieg._trad_data', return_value=texts):
            self.assertEqual(authored_oob_contract('.', compiled)['test']['companies'], 1)
            for key, kind in ((company_key, 'company'), (platoon_key, 'platoon')):
                with self.subTest(kind=kind):
                    texts[bytes.fromhex(key)] = 'Wrong name'
                    with self.assertRaisesRegex(ValueError, 'Authored ' + kind + ' name mismatch'):
                        authored_oob_contract('.', compiled)
                    texts[bytes.fromhex(key)] = 'NA'
            del company['localized_name']
            del platoon['localized_name']
            texts.update({bytes.fromhex(company_key): company['name'],
                          bytes.fromhex(platoon_key): platoon['name']})
            self.assertEqual(authored_oob_contract('.', compiled)['test']['companies'], 1)

    def test_standalone_division_uses_localized_organization_name(self):
        from warno_ag.authoring import _compile_oob

        definition = {
            'name': '1st Armor Battalion', 'organization': '1st Armor Regiment',
            'organization_text': {'en': '1st Armor Regiment', 'ru': 'NA'},
            'strategic': {'type': 'mechanized', 'battle_role': 'fighter',
                          'visual': 'west_german_armor'},
            'companies': [{'id': 'c1', 'name': 'Company', 'hq': False,
                           'platoons': [{'id': 'p1', 'name': 'Platoon', 'hq': False,
                                         'units': [{'type': 'tank', 'count': 1}]}]}],
        }
        row = {'id': 'armor', 'side': 'nato', 'definition': definition}

        def compile_oob():
            return _compile_oob(row, 'example', {'country': 'US', 'side': 'nato'},
                                {'Descriptor_StrategicPack_tank': {}})

        oob = compile_oob()
        division = oob['division_definition']
        self.assertEqual(division['name_token'], oob['organization']['name_token'])
        self.assertEqual(field({}, division['localized_name'], 'RU'), 'NA')
        self.assertEqual(field({}, division['localized_name'], 'US'), '1st Armor Regiment')

        # An explicit formation owns its division name independently of the regiment.
        definition['formation'] = {
            'division_id': 'division', 'regiment_id': 'regiment',
            'division_text': {'en': 'Armor Division', 'ru': 'NA'},
        }
        division = compile_oob()['division_definition']
        self.assertEqual(field({}, division['localized_name'], 'US'), 'Armor Division')

        del definition['formation']
        del definition['organization_text']
        oob = compile_oob()
        division = oob['division_definition']
        self.assertEqual(division['name'], '1st Armor Regiment')
        self.assertEqual(division['localized_name'], {'en': '1st Armor Regiment', 'ru': 'NA'})
        company = oob['companies'][0]
        self.assertEqual(company['localized_name'], {'en': 'Company', 'ru': 'NA'})
        self.assertEqual(company['platoons'][0]['localized_name'], {'en': 'Platoon', 'ru': 'NA'})


if __name__ == '__main__':
    unittest.main()
