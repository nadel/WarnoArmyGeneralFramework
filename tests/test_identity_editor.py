"""Identity isolation, localization, safe saves and desktop form integration."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

from warno_ag.campaign_identity import campaign_identity
from warno_ag.identity_project import IdentityProject, compose_header, split_header
from warno_ag.localisation import compile_localisation


class IdentityFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / 'campaign'
        self.folder.mkdir()
        self.write('campaign.yaml', {
            'schema': 1, 'id': 'old_campaign', 'template': 'old_profile',
            'title': {'en': 'Old Campaign', 'ru': 'Old title translation'},
            'summary': {'en': 'Leave this alone.', 'ru': 'Old summary'},
            'menu': {'header': {'en': '#US #SOV #medium{OLD REGION} Old Campaign', 'ru': 'Old header'},
                     'subtitle': {'en': 'Existing subtitle', 'ru': 'Old subtitle'},
                     'description': {'en': 'Old description', 'ru': 'Old description translation'},
                     'side_forces': {'nato': {'en': '#US Existing forces', 'ru': 'Old NATO'},
                                     'pact': {'en': '#SOV Existing forces', 'ru': 'Old Pact'}},
                     'side_titles': {'nato': {'en': 'Army', 'ru': 'Army'}},
                     'image': 'artwork/menu.png', 'attacker': 'pact'}})
        self.write('profile.yaml', {'id': 'old_profile',
                                   'template': {'campaign_id': 'CampagneStrat_Bruderkrieg'},
                                   'strategic_map': {'id': 'old_grid', 'map_name': 'AGF_old_campaign_digest'},
                                   'event_images': {'photo': 'AGF_EVT_private_photo', 'stock': 'StockPhoto'}})
        self.write('world.yaml', {'id': 'world', 'map_name': 'AGF_old_campaign_digest', 'objects': []})
        self.write('event-images.yaml', {'namespace': 'private', 'images': {'photo': 'artwork/old_campaign.png'}})
        self.write('localization.yaml', {'schema': 1, 'source_language': 'en',
                                         'translations': {'en': {}, 'de': {'Unrelated': 'Keep this'}, 'fr': {}}})
        self.project = IdentityProject(self.folder)

    def write(self, name, value):
        (self.folder / name).write_text(yaml.safe_dump(value, sort_keys=False), encoding='utf-8')

    def read(self, name):
        return yaml.safe_load((self.folder / name).read_text(encoding='utf-8'))

    def changed(self, **kwargs):
        return {**self.project.values, 'id': 'coastal_defense', 'name': 'Coastal Defense',
                'region': 'ABKHAZIA', 'description': 'A landing begins. Defend the coast. Reinforcements are coming.',
                'nato': '#US Forces', 'pact': '#SOV Forces', **kwargs}

class IdentityProjectTests(IdentityFixture):
    def test_major_minor_edit_resets_build_counter(self):
        self.write('version.yaml', {'major': 0, 'minor': 1, 'build': 27})
        self.project = IdentityProject(self.folder)
        self.assertEqual((self.project.values['major'], self.project.values['minor']), ('0', '1'))
        backup = self.project.save({**self.project.values, 'major': '1', 'minor': '2'})
        self.assertEqual(self.read('version.yaml'), {'major': 1, 'minor': 2, 'build': 0})
        self.assertEqual(yaml.safe_load((backup / 'version.yaml').read_text(encoding='utf-8')),
                         {'major': 0, 'minor': 1, 'build': 27})

    def test_save_coordinates_identity_and_preserves_unrelated_fields(self):
        before = copy.deepcopy(self.project.documents)
        backup = self.project.save(self.changed())
        campaign, profile = self.read('campaign.yaml'), self.read('profile.yaml')
        self.assertEqual((campaign['id'], campaign['template'], profile['id']), ('coastal_defense',) * 3)
        self.assertEqual(campaign['title'], {'en': 'Coastal Defense', 'ru': 'NA'})
        self.assertEqual(campaign['menu']['header']['en'], '#US #SOV #medium{ABKHAZIA} Coastal Defense')
        self.assertEqual(campaign['summary'], before['campaign.yaml']['summary'])
        for key in ('subtitle', 'image', 'attacker', 'side_titles'):
            self.assertEqual(campaign['menu'][key], before['campaign.yaml']['menu'][key])
        self.assertEqual(profile['template'], before['profile.yaml']['template'])
        self.assertEqual(profile['strategic_map']['map_name'], 'AGF_coastal_defense')
        self.assertEqual(self.read('world.yaml')['map_name'], 'AGF_coastal_defense')
        self.assertEqual(self.read('event-images.yaml')['namespace'], 'coastal_defense')
        self.assertEqual(self.read('event-images.yaml')['images']['photo'], 'artwork/old_campaign.png')
        self.assertEqual(profile['event_images'], {'photo': 'AGF_EVT_coastal_defense_photo', 'stock': 'StockPhoto'})
        for name in ('campaign.yaml', 'profile.yaml', 'world.yaml', 'event-images.yaml', 'localization.yaml'):
            self.assertEqual(yaml.safe_load((backup / name).read_text(encoding='utf-8')), before[name])
        before_identity = campaign_identity({'campaign': before['campaign.yaml']})
        after_identity = campaign_identity({'campaign': campaign})
        for key in ('guid', 'scenario', 'mod_name', 'local_mod_id'):
            self.assertNotEqual(before_identity[key], after_identity[key])
        reopened = IdentityProject(self.folder)
        self.assertEqual(reopened.values, self.changed())
        self.assertIsNone(reopened.save(reopened.values))

    def test_localization_placeholders_pass_native_validation(self):
        self.project.save(self.changed(description='Arrive on turn %1. #US then #SOV.'))
        localization = self.read('localization.yaml')
        for language in ('de', 'fr'):
            table = localization['translations'][language]
            self.assertEqual(table['Coastal Defense'], 'NA')
            self.assertEqual(table['#US Forces'], 'NA #US')
            self.assertEqual(table['Arrive on turn %1. #US then #SOV.'], 'NA %1 #US #SOV')
        self.assertEqual(localization['translations']['de']['Unrelated'], 'Keep this')
        with patch('warno_ag.bruderkrieg._authored_text_base', return_value={}):
            compile_localisation(localization, {'campaign': self.read('campaign.yaml')})

    def test_missing_localization_is_created(self):
        (self.folder / 'localization.yaml').unlink()
        self.project = IdentityProject(self.folder)
        self.project.save(self.changed())
        self.assertEqual(set(self.read('localization.yaml')['translations']), {'de', 'es', 'fr', 'pl', 'zh'})

    def test_existing_text_and_map_identity_survive_description_only_edit(self):
        before = copy.deepcopy(self.project.documents)
        self.project.save({**self.project.values, 'description': 'New description'})
        campaign = self.read('campaign.yaml')
        self.assertEqual(campaign['title'], before['campaign.yaml']['title'])
        self.assertEqual(campaign['menu']['header'], before['campaign.yaml']['menu']['header'])
        self.assertEqual(campaign['menu']['side_forces'], before['campaign.yaml']['menu']['side_forces'])
        for name in ('profile.yaml', 'world.yaml', 'event-images.yaml'):
            self.assertEqual(self.read(name), before[name])

    def test_defaults_apply_only_to_missing_force_descriptions(self):
        campaign = self.read('campaign.yaml')
        del campaign['menu']['side_forces']
        self.write('campaign.yaml', campaign)
        self.project = IdentityProject(self.folder)
        self.assertEqual(self.project.values['nato'], '#US Forces')
        self.assertEqual(self.project.values['pact'], '#SOV Forces')
        self.project.save(self.project.values)
        self.assertEqual(self.read('campaign.yaml')['menu']['side_forces']['pact'], {'en': '#SOV Forces', 'ru': 'NA'})

    def test_duplicate_sibling_id_rejected_without_writes(self):
        sibling = self.folder.parent / 'other'
        sibling.mkdir()
        (sibling / 'campaign.yaml').write_text('id: coastal_defense\n', encoding='utf-8')
        before = {name: (self.folder / name).read_bytes() for name in self.project.documents}
        with self.assertRaisesRegex(ValueError, 'already used'):
            self.project.save(self.changed())
        self.assertEqual(before, {name: (self.folder / name).read_bytes() for name in before})
        self.assertFalse((self.folder / 'backups').exists())

    def test_invalid_input_rejected_without_writes(self):
        for change in ({'id': '../bad'}, {'id': 'A bad id'}, {'id': 'a' * 49},
                       {'name': 'Name has four words'}, {'region': 'Bad}region'},
                       {'flags': '#US #US'}, {'flags': '#medium{US}'}, {'description': ''}, {'pact': ''}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.project.save(self.changed(**change))
        self.assertEqual(self.read('campaign.yaml')['id'], 'old_campaign')
        self.assertFalse((self.folder / 'backups').exists())

    def test_external_edit_and_new_dependency_rejected(self):
        self.write('world.yaml', {'map_name': 'external'})
        with self.assertRaisesRegex(ValueError, 'reopen'):
            self.project.save(self.changed())
        self.assertEqual(self.read('world.yaml')['map_name'], 'external')
        self.assertEqual(self.read('campaign.yaml')['id'], 'old_campaign')

    def test_write_failure_rolls_back_all_files(self):
        import os
        replace = os.replace
        calls = 0

        def fail_second(source, destination):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError('Simulated write failure')
            return replace(source, destination)

        before = {name: (self.folder / name).read_bytes() for name in self.project.documents}
        with patch('warno_ag.terrain_campaign.os.replace', side_effect=fail_second):
            with self.assertRaisesRegex(OSError, 'Simulated'):
                self.project.save(self.changed())
        self.assertEqual(before, {name: (self.folder / name).read_bytes() for name in before})
        self.assertEqual(self.project.documents['campaign.yaml']['id'], 'old_campaign')

    def test_unique_generated_ids_fit_format(self):
        ids = {self.project.new_identifier('123 Coastal Defense ' * 10) for _ in range(50)}
        self.assertEqual(len(ids), 50)
        for identifier in ids:
            self.assertRegex(identifier, r'^[a-z][a-z0-9_]{0,47}$')

    def test_header_round_trip_and_plain_header(self):
        header = '#FR #RFA #medium{BLACK SEA} Coastal Defense'
        parts = split_header(header)
        self.assertEqual(compose_header(parts['flags'], parts['region'], parts['name']), header)
        self.assertEqual(split_header('Plain Title'), {'flags': '', 'region': '', 'name': 'Plain Title'})
        self.assertEqual(compose_header('US SOV', 'REGION', 'Title'), '#US #SOV #medium{REGION} Title')


class IdentityDesktopTests(IdentityFixture):
    def setUp(self):
        super().setUp()
        import tkinter as tk
        from warno_ag.identity_editor import IdentityEditor
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        root.withdraw()
        self.addCleanup(root.destroy)
        self.app = IdentityEditor(root)
        self.app.campaign_path.set(str(self.folder))
        self.app.open()

    def test_form_preview_save_and_reopen(self):
        self.app.fields['name'].set('Coastal Defense')
        self.app.fields['region'].set('ABKHAZIA')
        self.app.generate_id()
        identifier = self.app.fields['id'].get()
        self.assertIn('#medium{ABKHAZIA} Coastal Defense', self.app.preview.get())
        self.assertTrue(self.app.save())
        self.app.open()
        self.assertEqual(self.app.fields['id'].get(), identifier)
        self.assertEqual(self.read('campaign.yaml')['title']['en'], 'Coastal Defense')

    def test_cancel_close_and_invalid_save_preserve_changes(self):
        self.app.fields['name'].set('Too many words here')
        with patch('warno_ag.identity_editor.messagebox.showerror'):
            self.assertFalse(self.app.save())
        with patch('warno_ag.identity_editor.messagebox.askyesnocancel', return_value=None):
            self.assertFalse(self.app.discard())
        self.assertEqual(self.read('campaign.yaml')['title']['en'], 'Old Campaign')


if __name__ == '__main__':
    unittest.main()
