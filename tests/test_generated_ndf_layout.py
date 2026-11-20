import tempfile
import unittest
from pathlib import Path

from warno_ag.generated_ndf import GRAPH_STEMS, generated_layout, graph_path
from warno_ag.modgen_registry import authored_build_name, authored_registry_path
from warno_ag.modconfig import validate_modgen_layout


class GeneratedNDFLayoutTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.gen = self.root / 'Gen'
        self.name = 'WarnoAGFEditorBuildTest'

    def write(self, relative, companions=False):
        path = self.gen / 'NDF' / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'graph')
        if companions:
            path.with_suffix('.txn.tag').write_bytes(b'tag')
            path.with_suffix('.dbg').write_bytes(b'dbg')
        return path

    def layout(self, suffix):
        for stem in GRAPH_STEMS:
            self.write(stem + suffix, companions=suffix == '.txn')
        registry = (f'Localisation/{self.name}/DicoDef.txn' if suffix == '.txn'
                    else f'Localisation/{self.name}.ndfbin')
        pack = (f'ResourcePacks/{self.name}/ResourcePackDefinition.txn'
                if suffix == '.txn' else f'ResourcePacks/{self.name}.ndfbin')
        self.write(registry, companions=suffix == '.txn')
        self.write(pack, companions=suffix == '.txn')

    def test_old_and_new_complete_layouts_select_the_matching_registry(self):
        for suffix in ('.ndfbin', '.txn'):
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as directory:
                self.root = Path(directory)
                self.gen = self.root / 'Gen'
                self.layout(suffix)
                self.assertEqual(generated_layout(self.gen), suffix)
                self.assertEqual(graph_path(self.gen, 'UI/Components').suffix, suffix)
                self.assertEqual(authored_registry_path(self.root).suffix, suffix)
                self.assertEqual(authored_build_name(self.root), self.name)

    def test_rejects_mixed_ambiguous_and_incomplete_layouts(self):
        self.layout('.txn')
        self.write('GFX/Pawn.ndfbin')
        with self.assertRaisesRegex(ValueError, 'Expected one generated NDF graph'):
            generated_layout(self.gen)
        (self.gen / 'NDF/GFX/Pawn.ndfbin').unlink()
        (self.gen / 'NDF/UI/Components.dbg').unlink()
        with self.assertRaisesRegex(ValueError, 'lacks a companion'):
            generated_layout(self.gen)
        self.write('UI/Components.dbg')
        self.write(f'Localisation/{self.name}.ndfbin')
        with self.assertRaisesRegex(ValueError, 'exactly one official AGF'):
            generated_layout(self.gen)
        (self.gen / 'NDF/Localisation' / (self.name + '.ndfbin')).unlink()
        (self.gen / 'NDF/GFX/Deck.txn').unlink()
        self.write('GFX/Deck.ndfbin')
        with self.assertRaisesRegex(ValueError, 'mix .ndfbin and .txn'):
            generated_layout(self.gen)

    def test_modgen_revision_must_match_complete_graph_layout(self):
        clusters = ('GFX/Deck', 'GFX/Depiction', 'GFX/Division',
                    'GFX/Pawn', 'UI/BattleOrder', 'UI/Components')
        for revision, suffix in (('201602', '.ndfbin'), ('210942', '.txn'),
                                 ('211352', '.txn'), ('212400', '.txn')):
            config = ('[Properties]\nModGenVersion = ' + revision + '\n[Config]\n' +
                      ''.join(name + '=' + '0' * 32 + '\n' for name in clusters)).encode()
            self.assertEqual(validate_modgen_layout(config, suffix), revision)
            wrong = '.txn' if suffix == '.ndfbin' else '.ndfbin'
            with self.assertRaisesRegex(ValueError, 'does not match'):
                validate_modgen_layout(config, wrong)
            with self.assertRaisesRegex(ValueError, 'cluster inventory'):
                validate_modgen_layout(config.replace(b'UI/Components=', b'UI/Other='), suffix)


if __name__ == '__main__':
    unittest.main()
