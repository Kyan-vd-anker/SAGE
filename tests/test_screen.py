import importlib.util
import struct
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sage import config, server

_spec = importlib.util.spec_from_file_location('screen_module', Path(__file__).resolve().parent.parent / 'sage' / 'addons' / 'screen' / 'module.py')
screen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(screen)


class Base(unittest.TestCase):
    def setUp(self):
        p = patch.multiple(config, SCREEN_TOKEN='secret', SCREEN_SECONDS=300)
        p.start()
        self.addCleanup(p.stop)
        screen.close()


def stl_ascii(path, triangles=1):
    lines = ['solid t']
    for i in range(triangles):
        lines += ['facet normal 0 0 1', 'outer loop', f'vertex {i} 0 0', f'vertex {i + 2} 0 0', f'vertex {i} 4 0', 'endloop', 'endfacet']
    Path(path).write_text('\n'.join(lines + ['endsolid']), encoding='utf-8')


class StateTests(Base):
    def test_show_replaces_and_close_clears(self):
        first = screen.show({'kind': 'text', 'title': 'a', 'data': {}})
        self.assertEqual(screen.poll(0, 0)['item']['title'], 'a')
        second = screen.show({'kind': 'text', 'title': 'b', 'data': {}})
        self.assertGreater(second, first)
        self.assertEqual(screen.poll(first, 0)['item']['title'], 'b')
        screen.close()
        self.assertIsNone(screen.poll(0, 0)['item'])

    def test_stale_dismiss_does_not_close_the_newer_item(self):
        old = screen.show({'kind': 'text', 'title': 'a', 'data': {}})
        screen.show({'kind': 'text', 'title': 'b', 'data': {}})
        self.assertFalse(screen.dismiss(old))
        self.assertEqual(screen.poll(-1, 0)['item']['title'], 'b')
        self.assertTrue(screen.dismiss(screen.poll(-1, 0)['seq']))
        self.assertIsNone(screen.poll(-1, 0)['item'])

    def test_expired_items_close_themselves(self):
        seq = screen.show({'kind': 'text', 'title': 'a', 'data': {}})
        screen._state['item']['expires'] = time.time() - 1
        result = screen.poll(seq, 0)
        self.assertIsNone(result['item'])
        self.assertGreater(result['seq'], seq)

    def test_poll_waits_for_a_change_then_gives_up(self):
        seq = screen.poll(-1, 0)['seq']
        started = time.time()
        self.assertEqual(screen.poll(seq, 0.2)['seq'], seq)
        self.assertGreaterEqual(time.time() - started, 0.15)

    def test_token(self):
        self.assertTrue(screen.token_ok('secret'))
        self.assertFalse(screen.token_ok('nope'))
        self.assertFalse(screen.token_ok(''))
        with patch.object(config, 'SCREEN_TOKEN', ''):
            self.assertFalse(screen.token_ok(''))


class BuilderTests(Base):
    def test_ascii_and_binary_stl_become_unit_box_triangles(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / 'a.stl'
            stl_ascii(a)
            out = screen.mesh_triangles(a)
            self.assertEqual(len(out), 9)
            self.assertTrue(all(0 <= v <= 1 for v in out))
            b = Path(tmp) / 'b.stl'
            tri = struct.pack('<12fH', 0, 0, 1, 0, 0, 0, 5, 0, 0, 0, 5, 0, 0)
            b.write_bytes(b'\0' * 80 + struct.pack('<I', 1) + tri)
            self.assertEqual(len(screen.mesh_triangles(b)), 9)

    def test_models_are_centred_and_bad_facets_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            flat = Path(tmp) / 'flat.stl'
            flat.write_text('solid t\nvertex 0 0 0\nvertex 10 0 0\nvertex 0 2 0\nvertex 0 0 0\nvertex x 0 0\nvertex 0 1 0\nvertex 1 1 1\nvertex 2 2 2\nvertex 3 3 3\n')
            out = screen.mesh_triangles(flat)
            self.assertEqual(len(out), 18)      # the facet with the bad vertex is gone, the rest stay aligned
            ys = out[1::3]
            self.assertAlmostEqual((min(ys) + max(ys)) / 2, 0.5, places=1)

    def test_big_meshes_are_decimated(self):
        with tempfile.TemporaryDirectory() as tmp:
            big = Path(tmp) / 'big.stl'
            stl_ascii(big, 30000)
            self.assertLessEqual(len(screen.mesh_triangles(big)) // 9, 20000)

    def test_unreadable_mesh_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / 'e.stl'
            empty.write_text('nothing')
            with self.assertRaises(ValueError):
                screen.mesh_triangles(empty)

    def test_search_rejects_bad_urls_and_caps_items(self):
        items = [{'title': f't{i}', 'url': 'https://x.test/' + str(i), 'snippet': 's'} for i in range(20)]
        built = screen.build_item('search', {'items': items + [{'title': 'bad', 'url': 'javascript:alert(1)'}]})
        self.assertEqual(len(built['data']['items']), 12)
        with self.assertRaises(ValueError):
            screen.build_item('search', {'items': [{'title': 'bad', 'url': 'javascript:alert(1)'}]})

    def test_image_must_be_inside_workspace_or_vault(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'workspace').mkdir()
            (root / 'workspace' / 'a.png').write_bytes(b'\x89PNG')
            (root / 'secret.png').write_bytes(b'\x89PNG')
            with patch.object(config, 'WORKSPACE', root / 'workspace'), patch.object(config, 'VAULT', root / 'vault'):
                self.assertTrue(screen.build_item('image', {'path': 'a.png'})['data']['src'].startswith('data:image/png;base64,'))
                with self.assertRaises(ValueError):
                    screen.build_item('image', {'path': '../secret.png'})
                with self.assertRaises(ValueError):
                    screen.build_item('image', {'path': str(root / 'secret.png')})

    def test_map_by_position_and_cached_place(self):
        self.assertEqual(screen.build_item('map', {'lat': 52.37, 'lon': 4.89})['data']['lat'], 52.37)
        with patch.object(screen, '_geocoded', {}), patch.object(screen, '_geocode', return_value=(1.0, 2.0)) as geo:
            screen.build_item('map', {'place': 'Delft'})
            screen.build_item('map', {'place': 'delft'})
        self.assertEqual(geo.call_count, 1)
        with self.assertRaises(ValueError):
            screen.build_item('map', {'lat': 200, 'lon': 0})

    def test_text_and_unknown_kind(self):
        with self.assertRaises(ValueError):
            screen.build_item('text', {'text': 'x' * 4001})
        with self.assertRaises(ValueError):
            screen.build_item('nonsense', {})
        self.assertEqual(screen.build_item('text', {'text': 'hi'})['data']['text'], 'hi')


class RouteTests(Base):
    def test_tool_needs_a_token_setting_and_shows(self):
        with patch.object(config, 'SCREEN_TOKEN', ''):
            self.assertIn('not set up', screen._show_tool({'kind': 'text', 'text': 'hi'}))
        screen.poll(-1, 0)      # a helper checked in
        self.assertIn('Showing text', screen._show_tool({'kind': 'text', 'text': 'hi'}))
        self.assertEqual(screen.poll(-1, 0)['item']['kind'], 'text')
        self.assertIn('could not show', screen._show_tool({'kind': 'nonsense'}))
        screen._close_tool({})
        self.assertIsNone(screen.poll(-1, 0)['item'])

    def test_routes_reject_a_wrong_token(self):
        q = lambda key, default='': {'token': 'wrong'}.get(key, default)
        with self.assertRaises(PermissionError):
            screen._poll_route(q)
        with self.assertRaises(PermissionError):
            screen._dismiss_route({'token': '', 'seq': 1})
        good = lambda key, default='': {'token': 'secret'}.get(key, default)
        self.assertIn('seq', screen._poll_route(good))

    def test_a_silent_helper_is_reported(self):
        screen._state['last_poll'] = 0
        self.assertIn('has not checked in', screen._show_tool({'kind': 'text', 'text': 'hi'}))

    def test_odd_input_is_a_clean_error(self):
        self.assertFalse(screen.token_ok('sécret'))
        with self.assertRaises(ValueError):
            screen._dismiss_route({'token': 'secret', 'seq': None})

    def test_login_is_skipped_only_for_screen_paths(self):
        stub = SimpleNamespace(client_address=('192.168.1.50', 1), session_valid=lambda: False)
        with patch.object(config, 'PASSWORD', 'pw'):
            for path in ('/api/screen/poll', '/static/screen.html', '/static/screen.js'):
                self.assertFalse(server.Handler.login_required(stub, path, 'GET'), path)
            self.assertTrue(server.Handler.login_required(stub, '/api/plan', 'GET'))
            self.assertTrue(server.Handler.login_required(stub, '/api/screen/describe', 'POST'))      # the existing vision endpoint keeps its login
            self.assertTrue(server.Handler.login_required(stub, '/static/app.js', 'GET'))


if __name__ == '__main__':
    unittest.main()
