import shutil
import subprocess
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / 'sage' / 'static'


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class StaticScriptSyntaxTests(unittest.TestCase):
    def test_every_dashboard_script_parses(self):
        # one syntax error in app.js stops every page from switching, so catch it before it ships
        for script in sorted(STATIC.glob('*.js')):
            result = subprocess.run(['node', '--check', str(script)], capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, f'{script.name}: {result.stderr[:300]}')


if __name__ == '__main__':
    unittest.main()
