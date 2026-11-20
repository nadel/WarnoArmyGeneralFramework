import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from warno_ag.editor_native_script import (capture_native_script_catalog,
                                           capture_native_script_catalog_files)
from warno_ag.game_resources import ResourceSet
from warno_ag.native_campaign_source import capture_native_campaign, verify_native_snapshot
from warno_ag.scenario_layout import ROOT_MAP, SCENARIO, ScenarioLayout
from warno_ag.storage import sha256


class NativeSnapshotLayoutTests(unittest.TestCase):
    def test_capture_and_script_browser_use_both_installed_layouts(self):
        root_name = os.environ.get('WARNO_GAME_ROOT')
        if not root_name:
            self.skipTest('Set WARNO_GAME_ROOT to test installed Definition archives')
        root = Path(root_name)
        for revision, count in (('201602', 1729), ('210942', 1709),
                                ('211352', 1709), ('212400', 1709)):
            archive = root / 'Data/PC' / revision / 'Scenarios' / f'{SCENARIO}_Definition.dat'
            if not archive.is_file():
                self.skipTest(f'Missing installed {revision} Definition')
            with self.subTest(revision=revision), tempfile.TemporaryDirectory() as temporary:
                definition = ResourceSet.archive(archive)
                layout_revision = '210942' if revision == '211352' else revision
                script_path = ScenarioLayout(layout_revision).resource_path('GDScript')
                script_raw = definition.read(script_path)
                projection = {'scenario': SCENARIO, 'map': {'name': ROOT_MAP},
                              'source_definition': {'revision': revision, 'archive': str(archive)},
                              'script': {'path': script_path, 'sha256': sha256(script_raw)}}
                image = io.BytesIO()
                Image.new('RGB', (2, 2)).save(image, format='WEBP')
                game = SimpleNamespace(root=root, map=lambda name, kind: SimpleNamespace(
                    read=lambda path: image.getvalue()))
                reader = SimpleNamespace(game=game, read=lambda scenario: projection,
                    resource_sets=lambda scenario, map_name: {'scenario_definition': definition})
                snapshot = Path(temporary) / 'snapshot'
                manifest = capture_native_campaign(reader, SCENARIO, snapshot)
                self.assertGreater(verify_native_snapshot(snapshot)['resources_verified'], 0)
                resource = next(row for row in manifest['resources'] if row['path'] == script_path)
                self.assertEqual(resource['origin']['archive'], str(archive))
                captured = json.loads((snapshot / 'campaign.json').read_text(encoding='utf-8'))
                self.assertEqual(captured['source_definition']['revision'], revision)
                self.assertEqual(captured['script']['path'], script_path)
                with patch('warno_ag.editor_native_script.GameResources'), patch(
                        'warno_ag.editor_native_script.NativeCampaignReader') as native_reader:
                    native_reader.return_value.translations.return_value = {'en': {}, 'ru': {}}
                    catalog = capture_native_script_catalog(snapshot)
                    self.assertEqual(len(catalog['nodes']), count)
                    direct = capture_native_script_catalog_files(
                        snapshot / 'native-source.json', snapshot / resource['file'],
                        snapshot / manifest['projection_file'])
                    self.assertEqual(direct['script_sha256'], sha256(script_raw))
                self.assertEqual(catalog['script_sha256'], sha256(script_raw))

                projection['script']['sha256'] = '0' * 64
                projection_raw = json.dumps(projection).encode('utf-8')
                (snapshot / 'campaign.json').write_bytes(projection_raw)
                manifest['projection_sha256'] = sha256(projection_raw)
                (snapshot / 'native-source.json').write_text(json.dumps(manifest), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'differs from its projection'):
                    capture_native_script_catalog_files(
                        snapshot / 'native-source.json', snapshot / resource['file'],
                        snapshot / 'campaign.json')


if __name__ == '__main__':
    unittest.main()
