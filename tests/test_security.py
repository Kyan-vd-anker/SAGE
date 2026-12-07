import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sage import config, db, plugins, server


class PluginApproval(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'test.db', VAULT=root / 'vault', WORKSPACE=root / 'workspace', PLUGIN_DIR=root / 'plugins')
        p.start()
        self.addCleanup(p.stop)
        config.PLUGIN_DIR.mkdir()
        db.init()
        self.write('probe', "import os\ndef run(arguments, context):\n    return {'secret': os.environ.get('SAGE_TEST_SECRET', ''), 'cwd': os.getcwd()}\n")
        self.write('slow', "import time\ndef run(arguments, context):\n    time.sleep(5)\n")
        self.write('bad', "def run(arguments, context):\n    raise ValueError('nope')\n")

    def write(self, name, code):
        (config.PLUGIN_DIR / f'{name}.py').write_text(code, encoding='utf-8')
        (config.PLUGIN_DIR / f'{name}.json').write_text(json.dumps({'name': name, 'description': 'x', 'permission': 'confirm', 'entrypoint': f'{name}.py:run'}), encoding='utf-8')

    def test_client_cannot_approve_without_the_issued_token(self):
        body = {'name': 'probe', 'arguments': {}}
        with self.assertRaises(PermissionError):
            plugins.call_from_request({**body, 'approved': True})
        with self.assertRaises(PermissionError):
            plugins.call_from_request({**body, 'approved': True, 'approval_token': 'guess'})

    def test_token_is_single_use_and_bound_to_the_arguments(self):
        first = plugins.call_from_request({'name': 'probe', 'arguments': {'a': 1}})
        self.assertEqual(first['status'], 'pending_approval')
        token = first['approval_token']
        with self.assertRaises(PermissionError):        # same token, different arguments
            plugins.call_from_request({'name': 'probe', 'arguments': {'a': 2}, 'approved': True, 'approval_token': token})
        with self.assertRaises(PermissionError):        # the failed attempt used the token up
            plugins.call_from_request({'name': 'probe', 'arguments': {'a': 1}, 'approved': True, 'approval_token': token})
        token = plugins.call_from_request({'name': 'probe', 'arguments': {'a': 1}})['approval_token']
        done = plugins.call_from_request({'name': 'probe', 'arguments': {'a': 1}, 'approved': True, 'approval_token': token})
        self.assertEqual(done['status'], 'completed')

    def test_unlisted_plugin_runs_without_sage_secrets_in_its_environment(self):
        with patch.dict(os.environ, {'SAGE_TEST_SECRET': 'hunter2'}):
            out = plugins.call('probe', {}, approved=True)['result']
        self.assertEqual(out['secret'], '')
        self.assertEqual(Path(out['cwd']).resolve(), config.WORKSPACE.resolve())

    def test_isolated_plugin_errors_and_time_limit(self):
        with self.assertRaises(ValueError):
            plugins.call('bad', {}, approved=True)
        with self.assertRaisesRegex(RuntimeError, 'limit'):
            plugins._run_isolated(config.PLUGIN_DIR / 'slow.py', 'run', {}, timeout=1)


class RequestTrust(unittest.TestCase):
    def check(self, method, headers, password=''):
        handler = object.__new__(server.Handler)
        handler.headers = headers
        with patch.object(config, 'PASSWORD', password):
            return handler.request_trusted(method)

    def test_cross_site_post_is_refused(self):
        self.assertFalse(self.check('POST', {'Host': '127.0.0.1:8000', 'Origin': 'https://evil.example'}))
        self.assertFalse(self.check('POST', {'Host': '127.0.0.1:8000', 'Origin': 'null'}))

    def test_same_origin_and_originless_requests_pass(self):
        self.assertTrue(self.check('POST', {'Host': '127.0.0.1:8000', 'Origin': 'http://127.0.0.1:8000'}))
        self.assertTrue(self.check('POST', {'Host': '127.0.0.1:8000'}))
        self.assertTrue(self.check('GET', {'Host': 'localhost:8000', 'Origin': 'https://evil.example'}))

    def test_rebinding_hostname_refused_only_without_a_password(self):
        self.assertFalse(self.check('GET', {'Host': 'attacker.example:8000'}))
        self.assertTrue(self.check('GET', {'Host': 'attacker.example:8000'}, password='x'))
        self.assertTrue(self.check('GET', {'Host': '192.168.1.20:8000'}))
        self.assertTrue(self.check('GET', {'Host': 'sage.tail1234.ts.net'}))
        with patch.object(config, 'ALLOWED_HOSTS', {'sage.lan'}):
            self.assertTrue(self.check('GET', {'Host': 'sage.lan'}))


if __name__ == '__main__':
    unittest.main()
