from pathlib import Path
import re
import tempfile
import unittest

from PIL import Image
import yaml

from warno_ag.campaign_menu import stage_menu
from warno_ag.division_emblems import RESOURCE, stage_emblems
from warno_ag.event_images import compile_event_images


class CampaignTextureStagingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / 'source'
        self.workspace = self.root / 'workspace'
        self.source.mkdir()
        bank = self.workspace / RESOURCE
        bank.parent.mkdir(parents=True)
        bank.write_text('Stock is TUIResourceTexture\n(FileName = "GameData:/stock.png")\n',
                        encoding='utf-8')
        artwork = self.source / 'artwork'
        artwork.mkdir()
        Image.new('RGBA', (64, 64), 'red').save(artwork / 'emblem.png')
        Image.new('RGBA', (400, 200), 'blue').save(artwork / 'menu.png')
        Image.new('RGBA', (8, 8), 'green').save(artwork / 'event.png')
        (self.source / 'emblems.yaml').write_text(yaml.safe_dump({
            'schema': 1, 'emblems': [{
                'token': 'Texture_Division_Emblem_AGF_Test',
                'image': 'artwork/emblem.png',
            }],
        }), encoding='utf-8')
        bilingual = {'ru': 'NA', 'en': 'Test'}
        (self.source / 'campaign.yaml').write_text(yaml.safe_dump({
            'id': 'test_campaign', 'menu': {
                'header': bilingual, 'subtitle': bilingual,
                'description': bilingual, 'side_forces': {
                    'nato': bilingual, 'pact': bilingual,
                }, 'image': 'artwork/menu.png', 'attacker': 'nato',
            },
        }), encoding='utf-8')

    def test_staged_emblem_menu_and_event_images_use_installed_texture_class(self):
        emblem = stage_emblems(self.source, self.workspace)
        menu = stage_menu(self.source, self.workspace)
        bank = (self.workspace / RESOURCE).read_text(encoding='utf-8')
        for token, asset in (
            (emblem['tokens'][0],
             'GameData/Assets/2D/Interface/UseOutGame/Division/Emblem/AGF_Test.png'),
            ('AGF_MenuMap_test_campaign', menu['asset']),
        ):
            self.assertRegex(bank, r'(?m)^' + re.escape(token) + r' is TUIResourceTexture$')
            self.assertIn(asset.replace('GameData/', 'GameData:/', 1), bank)
            self.assertTrue((self.workspace / asset).is_file())

        recipe = self.source / 'event-images.yaml'
        recipe.write_text(yaml.safe_dump({
            'schema': 'agf-event-images/v1', 'namespace': 'test_campaign',
            'images': {'photo': 'artwork/event.png'},
        }), encoding='utf-8')
        destination = self.root / 'event-output'
        report = compile_event_images(recipe, destination)
        fragment = (destination / 'event-texture-bank.ndf').read_text(encoding='utf-8')
        record, = report['images']
        self.assertIn('TUIResourceTexture(FileName=\'' +
                      record['asset'].replace('GameData/', 'GameData:/', 1) + '\')', fragment)
        self.assertIn(record['token'], fragment)
        self.assertTrue((destination / record['asset']).is_file())
        self.assertNotIn('TUIResourceTexture_Common', bank + fragment)

    def test_existing_emblem_token_collides_with_current_texture_class(self):
        bank = self.workspace / RESOURCE
        bank.write_text('Texture_Division_Emblem_AGF_Test is TUIResourceTexture\n',
                        encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'collides with a stock resource'):
            stage_emblems(self.source, self.workspace)


if __name__ == '__main__':
    unittest.main()
