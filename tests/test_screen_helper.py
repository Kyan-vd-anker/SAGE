import importlib.util
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location('sage_screen', Path(__file__).resolve().parent.parent / 'screen' / 'sage_screen.py')
helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(helper)

LAPTOP = {'x': 0, 'y': 0, 'w': 1920, 'h': 1080, 'primary': True, 'name': r'\\.\DISPLAY1'}
EXTERNAL = {'x': 1920, 'y': 0, 'w': 1920, 'h': 1080, 'primary': False, 'name': r'\\.\DISPLAY2'}


class MonitorTests(unittest.TestCase):
    def test_auto_prefers_the_external_monitor(self):
        self.assertIs(helper.pick_monitor([LAPTOP, EXTERNAL], 'auto'), EXTERNAL)
        self.assertIs(helper.pick_monitor([EXTERNAL, LAPTOP], 'auto'), EXTERNAL)

    def test_auto_with_one_monitor_uses_it(self):
        self.assertIs(helper.pick_monitor([LAPTOP], 'auto'), LAPTOP)

    def test_number_name_and_unknown_settings(self):
        self.assertIs(helper.pick_monitor([LAPTOP, EXTERNAL], '1'), LAPTOP)
        self.assertIs(helper.pick_monitor([LAPTOP, EXTERNAL], 'display2'), EXTERNAL)
        self.assertIs(helper.pick_monitor([LAPTOP, EXTERNAL], '9'), EXTERNAL)       # unknown: back to auto
        self.assertIs(helper.pick_monitor([LAPTOP, EXTERNAL], 'nonsense'), EXTERNAL)

    def test_no_monitors_is_an_error(self):
        with self.assertRaises(RuntimeError):
            helper.pick_monitor([], 'auto')

    def test_browser_command_places_the_window_on_the_monitor(self):
        command = helper.browser_command('http://s/static/screen.html#token=t', EXTERNAL, 'C:/p', 'edge.exe')
        self.assertEqual(command[0], 'edge.exe')
        self.assertIn('--app=http://s/static/screen.html#token=t', command)
        self.assertIn('--window-position=1920,0', command)
        self.assertIn('--window-size=1920,1080', command)
        self.assertIn('--user-data-dir=C:/p', command)


if __name__ == '__main__':
    unittest.main()
