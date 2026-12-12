import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sage import config, modules, routes, scheduler, tools

GOOD = '''
def register(api):
    api.tool('demo_ping', 'Ping the demo.', {"type": "object", "properties": {}}, lambda args: {"pong": True}, keywords=('demo ping',))
    api.route('GET', '/api/demo/ping', lambda q: {"pong": q('who', 'nobody')})
    api.route('POST', '/api/demo/echo', lambda body: {"echo": body})
    api.schedule_action('demo_sync', lambda payload: 'synced', 'Demo sync')
    api.brief_section(lambda now: ['Demo: all quiet'])
    api.guard('demo_ping', lambda text, args: None if 'please' in text else 'say please')
'''


def write_module(root, name, code=GOOD, manifest=None):
    folder = Path(root) / 'modules' / name
    folder.mkdir(parents=True)
    meta = {'name': name, 'description': 'test module', 'version': '0.1.0'}
    meta.update(manifest or {})
    (folder / 'module.json').write_text(json.dumps(meta), encoding='utf-8')
    (folder / 'module.py').write_text(code, encoding='utf-8')


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        patcher = patch.object(config, 'PLUGIN_DIR', self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        actions = dict(scheduler.ACTIONS)
        self.addCleanup(lambda: (scheduler.ACTIONS.clear(), scheduler.ACTIONS.update(actions)))
        modules.reset()
        self.addCleanup(modules.reset)

    def test_builtin_octoprint_loads_even_when_plugins_dir_is_elsewhere(self):
        names = {m['name']: m for m in modules.listing()}
        self.assertTrue(names['octoprint']['enabled'])
        self.assertTrue(names['octoprint']['builtin'])
        self.assertEqual(names['octoprint']['tools'], ['add_to_print_queue', 'confirm_print_bed_clear', 'get_print_queue',
                                                       'get_printer_status', 'list_printer_library', 'print_library_file', 'set_printer_power'])

    def test_user_module_registers_tools_routes_actions_brief_and_guard(self):
        write_module(self.root, 'demo')
        entry = next(m for m in modules.listing() if m['name'] == 'demo')
        self.assertTrue(entry['enabled'], entry)
        self.assertIn('demo_ping', [d['function']['name'] for d in tools.definitions()])
        self.assertEqual(tools.execute('demo_ping', {}), {'pong': True})
        self.assertEqual(tools.permission('demo_ping'), 'safe')
        self.assertIn('demo_ping', [d['function']['name'] for d in tools.definitions_for_query('please demo ping now', strict=True)])
        self.assertEqual(routes.get('/api/demo/ping', {'who': ['kyan']}), (True, {'pong': 'kyan'}))
        self.assertEqual(routes.post('/api/demo/echo', {'a': 1}), (True, {'echo': {'a': 1}}))
        self.assertIn('demo_sync', scheduler.ACTIONS)
        self.assertEqual(modules.brief_lines(None), ['Demo: all quiet'])
        self.assertEqual(modules.guard('demo_ping', 'ping', {}), 'say please')
        self.assertIsNone(modules.guard('demo_ping', 'please ping', {}))
        self.assertIsNone(modules.guard('other_tool', 'ping', {}))

    def test_disable_flag_lists_but_never_imports(self):
        write_module(self.root, 'demo', code='raise RuntimeError("must not be imported")')
        with patch.object(config, 'DISABLED_MODULES', {'demo', 'octoprint'}):
            modules.reset()
            listing = {m['name']: m for m in modules.listing()}
        self.assertFalse(listing['demo']['enabled'])
        self.assertIsNone(listing['demo']['error'])
        self.assertFalse(listing['octoprint']['enabled'])
        with patch.object(config, 'DISABLED_MODULES', {'octoprint'}):
            self.assertNotIn('get_printer_status', [d['function']['name'] for d in tools.definitions()])
            self.assertIsNone(modules.get('octoprint'))
            self.assertEqual(routes.get('/api/printer/status', {}), (False, None))

    def test_broken_modules_are_skipped_with_their_error(self):
        write_module(self.root, 'syntax_bad', code='def register(api:\n')
        write_module(self.root, 'no_register', code='x = 1\n')
        write_module(self.root, 'raises', code='def register(api):\n    api.tool("half_tool", "x", {}, lambda a: 1)\n    raise RuntimeError("boom")\n')
        write_module(self.root, 'good', code=GOOD.replace('demo_', 'good_').replace('/demo/', '/good/'))
        (self.root / 'modules' / 'bad_manifest').mkdir()
        (self.root / 'modules' / 'bad_manifest' / 'module.json').write_text('{nope', encoding='utf-8')
        listing = {m['name']: m for m in modules.listing()}
        for name in ('syntax_bad', 'no_register', 'raises', 'bad_manifest'):
            self.assertFalse(listing[name]['enabled'], name)
            self.assertTrue(listing[name]['error'], name)
        self.assertIn('boom', listing['raises']['error'])
        self.assertTrue(listing['good']['enabled'])
        self.assertNotIn('half_tool', [d['function']['name'] for d in tools.definitions()])   # nothing leaks from a failed register()

    def test_a_module_cannot_replace_a_builtin_or_an_existing_action(self):
        write_module(self.root, 'octoprint', code=GOOD)
        write_module(self.root, 'clash', code='def register(api):\n    api.schedule_action("morning_brief", lambda p: 1, "x")\n')
        listing = {m['name']: m for m in modules.listing()}
        self.assertTrue(listing['octoprint']['builtin'])             # the built-in one stays
        self.assertIn('printer', ' '.join(listing['octoprint']['tools']))
        self.assertFalse(listing['clash']['enabled'])
        self.assertIn('already exists', listing['clash']['error'])

    def test_listing_route(self):
        handled, value = routes.get('/api/modules', {})
        self.assertTrue(handled)
        self.assertIn('octoprint', [m['name'] for m in value['modules']])

    def test_entrypoint_must_stay_inside_the_folder(self):
        write_module(self.root, 'escape', manifest={'entrypoint': '../escape.py'})
        (self.root / 'modules' / 'escape.py').write_text(GOOD, encoding='utf-8')
        entry = next(m for m in modules.listing() if m['name'] == 'escape')
        self.assertFalse(entry['enabled'])


class OctoprintModuleTests(unittest.TestCase):
    def setUp(self):
        modules.reset()
        self.addCleanup(modules.reset)
        self.octo = modules.get('octoprint')

    def test_status_tool_and_route_use_the_module_client(self):
        with patch.object(self.octo, '_request', return_value={'state': {'text': 'Operational', 'flags': {'operational': True}}, 'temperature': {}}), \
                patch.object(config, 'OCTOPRINT_URL', 'http://printer.local'), patch.object(config, 'OCTOPRINT_API_KEY', 'k'):
            result = tools.execute('get_printer_status', {})
            self.assertTrue(result['operational'])
            self.assertEqual(routes.get('/api/printer/status', {})[1]['state'], 'Operational')

    def test_status_route_reports_an_unreachable_printer_instead_of_failing(self):
        with patch.object(config, 'OCTOPRINT_URL', 'http://printer.local'), patch.object(config, 'OCTOPRINT_API_KEY', 'k'), \
                patch.object(self.octo, '_request', side_effect=RuntimeError('Could not reach OctoPrint')):
            handled, value = routes.get('/api/printer/status', {})
        self.assertTrue(handled)
        self.assertFalse(value['connected'])

    def test_print_guard_requires_a_named_file(self):
        self.assertIn('directly ask', modules.guard('print_library_file', 'what is on the printer?', {'path': 'cube.gcode'}))
        self.assertIsNone(modules.guard('print_library_file', 'print cube.gcode', {'path': 'cube.gcode'}))


if __name__ == '__main__':
    unittest.main()
