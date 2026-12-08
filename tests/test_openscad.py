import base64
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sage import agent, config, db, openscad, routes, server


class OpenScadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        patcher = patch.multiple(config, DATA=root, DB_PATH=root / 'sage.db', VAULT=root / 'vault',
                                 WORKSPACE=root / 'workspace', CLAYKIT_PATH='claykit')
        patcher.start()
        self.addCleanup(patcher.stop)
        offline = patch('sage.openscad._command', return_value=None)   # no test runs the real claykit (or npx and the network)
        offline.start()
        self.addCleanup(offline.stop)
        db.init()
        self.source = 'let width = 20\npart block = box(width, 10, 4)\nassert block.closed\n'

    def test_error_context_shows_the_failing_line(self):
        source = '\n'.join(f'line{i}' for i in range(1, 11))
        context = openscad._error_context(source, "error (line 5, col 1): expected `)`")
        self.assertIn('5: line5', context)
        self.assertNotIn('9:', context)
        self.assertEqual(openscad._error_context(source, 'no line here'), '')

    def test_a_syntax_error_is_repaired_with_the_lines_before_it(self):
        broken = 'part a = box(10, 10\nassert a.closed\n'
        errors = [('', "error (line 2, col 1): expected `)` to close the argument list, found `assert`"), ('mesh.stl', '')]
        fixed = {'content': 'part a = box(10, 10, 5)\nassert a.closed'}
        with patch('sage.openscad._render', return_value=('mesh.stl', '')), patch('sage.openscad.llm.chat_message', return_value=fixed) as model:
            design_id = openscad.create_design('Fix', prompt='a triangle', source=self.source)['design']['id']
        with patch('sage.openscad._render', side_effect=errors), patch('sage.openscad.llm.chat_message', return_value=fixed) as model:
            version = openscad._render_generated(design_id, 'a triangle', broken)
        self.assertEqual(version['render_error'], '')
        self.assertIn('part a = box(10, 10, 5)', version['source'])
        self.assertIn('1: part a = box(10, 10', model.call_args.args[0][1]['content'])      # the lines before the reported one were shown to the model

    def test_each_version_saves_clay_and_stl_side_by_side(self):
        meshes = config.DATA / 'engineering' / 'openscad' / 'meshes'
        meshes.mkdir(parents=True)
        (meshes / 'preview.stl').write_bytes(b'solid x')
        with patch('sage.openscad._render', return_value=('preview.stl', '')):
            design = openscad.create_design('Wall Mount!', prompt='mount', source=self.source)['design']
        folder = config.DATA / 'engineering' / 'openscad' / 'files' / f"{design['id']}-wall-mount"
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ['v1.clay', 'v1.stl'])
        self.assertEqual((folder / 'v1.clay').read_text(encoding='utf-8'), self.source)

    def test_created_and_edited_models_are_immutable_versions(self):
        with patch('sage.openscad._render', return_value=('preview.stl', '')):
            created = openscad.create_design('Mount', prompt='Make a small mount', source=self.source)
            edited = openscad.save_source(created['design']['id'], self.source.replace('let width = 20', 'let width = 24'), 'Wider')

        self.assertEqual((created['version']['version'], edited['version']['version']), (1, 2))
        self.assertNotEqual(created['version']['source'], edited['version']['source'])
        self.assertEqual([item['version'] for item in openscad._design(created['design']['id'])['versions']], [2, 1])

    def test_ai_revision_uses_saved_source_and_creates_a_new_version(self):
        with patch('sage.openscad._render', return_value=('', 'claykit was not found.')) as render, \
                patch('sage.openscad.llm.chat_message', return_value={'content': '```clay\npart block = box(24, 10, 4)\n```'}) as model:
            created = openscad.create_design('Mount', prompt='Make a mount', source=self.source)
            result = openscad.revise_design(created['design']['id'], 'Make it wider')

        self.assertEqual(result['version']['version'], 2)
        self.assertIn(self.source, model.call_args.args[0][1]['content'])
        self.assertIn('box(24, 10, 4)', result['version']['source'])
        self.assertEqual(model.call_args.kwargs['model'], config.CODING_MODEL)
        self.assertEqual(render.call_count, 2)

    def test_schematic_is_analyzed_before_generating_the_model(self):
        image = {'name': 'diagram.png', 'data_b64': base64.b64encode(b'\x89PNG\r\n\x1a\nimage').decode('ascii')}
        with patch('sage.openscad._render', return_value=('', '')) , \
                patch('sage.openscad.llm.describe_image', return_value='A rectangular housing with two mounting holes.') as vision, \
                patch('sage.openscad.llm.chat_message', return_value={'content': self.source}) as model:
            openscad.create_design('Housing', prompt='Model this housing', images=[image])

        vision.assert_called_once()
        self.assertIn('two mounting holes', model.call_args.args[0][1]['content'])

    def test_missing_claykit_keeps_source_and_reports_preview_error(self):
        with patch('sage.openscad._command', return_value=None):
            result = openscad.create_design('Mount', prompt='Make a mount', source=self.source)

        self.assertIn('claykit was not found', result['version']['render_error'])
        self.assertEqual(openscad._version(result['version']['id'])['source'], self.source)
        self.assertIsNone(openscad.mesh_path(result['version']['id']))

    def test_dimensioned_orthographic_drawing_is_saved_per_model_version(self):
        with patch('sage.openscad._render', return_value=('mount.stl', '')):
            created = openscad.create_design('Mount', prompt='Make a mount', source=self.source)
        facts = {'parts': [{'name': 'block', 'bbox': {'min': [0, 0, 0], 'max': [10, 20, 30], 'size': [10, 20, 30]}, 'closed': True}]}
        svg = {'drawing.svg': b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'}
        with patch('sage.openscad._run', return_value=('', '', svg)) as run, patch('sage.openscad._facts', return_value=facts):
            drawing = openscad.create_technical_drawing(created['version']['id'])
            cached = openscad.create_technical_drawing(created['version']['id'])

        self.assertEqual(drawing['dimensions_mm'], {'x': 10, 'y': 20, 'z': 30})
        self.assertIn('<svg', drawing['svg'])
        self.assertEqual(cached['svg'], drawing['svg'])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0], 'drawing')

    def test_failed_assert_is_fed_back_to_the_model_as_a_repair(self):
        errors = [('', 'error (line 3, col 1): 1 assertion failed\n  left = 10, right = 50'), ('mesh.stl', '')]
        fixed = {'content': 'part a = box(50, 10, 5)\nassert a.size.x > 49'}
        with patch('sage.openscad._render', return_value=('mesh.stl', '')), patch('sage.openscad.llm.chat_message', return_value=fixed):
            design_id = openscad.create_design('Plate', prompt='a plate 50 wide', source=self.source)['design']['id']
        with patch('sage.openscad._render', side_effect=errors), patch('sage.openscad.llm.chat_message', return_value=fixed) as model:
            version = openscad._render_generated(design_id, 'a plate 50 wide', 'part a = box(10, 10, 5)\nassert a.size.x > 49\n')
        self.assertEqual(version['render_error'], '')
        self.assertIn('assertion failed', model.call_args.args[0][1]['content'])

    def test_facts_text_flags_open_meshes(self):
        facts = {'parts': [{'name': 'a', 'bbox': {'size': [10, 20, 5]}, 'volume': 1000.0, 'closed': False, 'pieces': 1}]}
        text = openscad._facts_text(facts)
        self.assertIn('10 × 20 × 5 mm', text)
        self.assertIn('NOT a closed solid', text)

    def test_external_file_references_are_rejected(self):
        for source in ('part a = import("outside.stl")', 'part a = import ( "/etc/passwd" )'):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, 'External file'):
                openscad.create_design('Unsafe', source=source)
        self.assertEqual(openscad.list_designs(), [])

    def test_api_routes_create_and_retrieve_a_design(self):
        with patch('sage.openscad._render', return_value=('', '')):
            handled, result = routes.post('/api/openscad/designs', {'title': 'Mount', 'source': self.source})

        self.assertTrue(handled)
        retrieved, design = routes.get(f"/api/openscad/designs/{result['design']['id']}", {})
        self.assertTrue(retrieved)
        self.assertEqual(design['versions'][0]['version'], 1)

    def test_chat_image_upload_is_described_as_temporary_context(self):
        image = {'name': 'diagram.png', 'data_b64': base64.b64encode(b'\x89PNG\r\n\x1a\nimage').decode('ascii')}
        with patch('sage.server.llm.describe_image', return_value='A labeled wiring schematic.') as vision:
            context = server.Handler._selected_image_context(None, [image], 'What is this?')

        self.assertIn('labeled wiring schematic', context)
        vision.assert_called_once()

    def test_chat_image_context_is_passed_as_reference_not_a_new_request(self):
        with patch('sage.agent.memory.capture', return_value=[]), \
                patch('sage.agent._relevant_context', return_value=([], [])), \
                patch('sage.agent.tools.definitions_for_query', return_value=[]), \
                patch('sage.agent.llm.chat_message', return_value={'content': 'A connector is visible.'}) as model:
            answer = agent.respond('What is shown?', image_context='A schematic with a 10k resistor.')

        self.assertEqual(answer, 'A connector is visible.')
        system = model.call_args.args[0][0]['content']
        self.assertIn('temporary visual analysis', system)
        self.assertIn('10k resistor', system)


if __name__ == '__main__':
    unittest.main()
