import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from warno_ag.registry_localisation import LANGUAGES, validate_registry_localisation


class RegistryIdentityTests(unittest.TestCase):
    def test_registry_sources_match_the_packaged_scenario(self):
        scenario = 'CampagneStrat_AGF12345678'
        names = ('TROPHIES', 'Scripting/Dialog', 'Scripting/Localization')
        sources = [f'GameData:/Localisation/{scenario}/{name}.csv' for name in names]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            registry = root / 'registry.ndfbin'
            registry.write_bytes(b'registry')
            declared = []
            for source in sources:
                stem = source.removeprefix('GameData:/').removesuffix('.csv')
                for language in LANGUAGES:
                    uri = f'ZZ:/Localisation/{stem}-{language}.dic'
                    path = root / 'Gen' / uri.removeprefix('ZZ:/')
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b'dictionary')
                    if language != 'DEV':
                        declared.append(uri)
            (root / 'Gen/DeclaredFiles.txt').write_text('\n'.join(declared) + '\n')

            def graph(entries):
                return {'objects': [
                    {'class': 'TLocalisationDicoResource', 'properties': [
                        {'property_name': 'FileName', 'value': {'value': source}}]}
                    for source in entries]}

            with patch('warno_ag.registry_localisation.authored_registry_path', return_value=registry), \
                    patch('warno_ag.registry_localisation.decode', return_value=(None, graph(sources))) as decoder:
                self.assertEqual(validate_registry_localisation(root, scenario)['required_dictionaries'], 24)
                mixed = sources.copy()
                mixed[1] = mixed[1].replace(scenario, 'CampagneStrat_Other')
                decoder.return_value = (None, graph(mixed))
                with self.assertRaisesRegex(ValueError, 'scenario identity'):
                    validate_registry_localisation(root, scenario)


if __name__ == '__main__':
    unittest.main()
