import json
import tempfile
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from sage import config, db, modules, scheduler, telegram, weather

FORECAST = {'daily': {'weather_code': [2], 'temperature_2m_min': [8.2], 'temperature_2m_max': [14.4], 'precipitation_probability_max': [40]}}


class BriefBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'test.db', VAULT=root / 'vault', WORKSPACE=root / 'workspace')
        p.start()
        self.addCleanup(p.stop)
        db.init()
        # nothing in these tests may reach the network
        guard = patch.object(urllib.request, 'urlopen', side_effect=AssertionError('network access in a test'))
        guard.start()
        self.addCleanup(guard.stop)
        modules.reset()
        self.addCleanup(modules.reset)


class WeatherTests(BriefBase):
    def test_off_without_a_location_or_when_web_access_is_off(self):
        with patch.object(config, 'BRIEF_LOCATION', ''):
            self.assertIsNone(weather.brief_line())
        with patch.object(config, 'BRIEF_LOCATION', '52.37,4.90'), patch.object(config, 'WEB_SEARCH_ENABLED', False):
            self.assertIsNone(weather.brief_line())

    def test_coordinates_make_a_line_and_send_only_the_location(self):
        urls = []
        with patch.object(config, 'BRIEF_LOCATION', '52.37,4.90'), patch.object(weather, '_get', side_effect=lambda url: urls.append(url) or FORECAST):
            line = weather.brief_line()
        self.assertEqual(line, 'Weather: partly cloudy, 8 to 14 degrees, 40% chance of rain.')
        self.assertEqual(len(urls), 1)
        self.assertIn('latitude=52.3700', urls[0])

    def test_place_name_is_geocoded_once_then_remembered(self):
        calls = []

        def fake(url):
            calls.append(url)
            return {'results': [{'name': 'Amsterdam', 'latitude': 52.37, 'longitude': 4.9}]} if 'geocoding' in url else FORECAST
        with patch.object(config, 'BRIEF_LOCATION', 'Amsterdam'), patch.object(weather, '_get', side_effect=fake):
            first = weather.brief_line()
            second = weather.brief_line()
        self.assertTrue(first.startswith('Weather in Amsterdam: partly cloudy'))
        self.assertEqual(first, second)
        self.assertEqual(sum('geocoding' in c for c in calls), 1)

    def test_any_failure_gives_no_line(self):
        for bad in (OSError('offline'), {'daily': {}}, 'not json', {'results': []}):
            with patch.object(config, 'BRIEF_LOCATION', 'Nowhere'), patch.object(weather, '_get', side_effect=bad if isinstance(bad, Exception) else None, return_value=bad):
                self.assertIsNone(weather.brief_line(), bad)
        with patch.object(config, 'BRIEF_LOCATION', '999,999'):
            self.assertIsNone(weather.brief_line())

    def test_below_zero_reads_cleanly(self):
        cold = {'daily': {'weather_code': [71], 'temperature_2m_min': [-2.4], 'temperature_2m_max': [2.6], 'precipitation_probability_max': [80]}}
        with patch.object(config, 'BRIEF_LOCATION', '1,1'), patch.object(weather, '_get', return_value=cold):
            self.assertEqual(weather.brief_line(), 'Weather: light snow, -2 to 3 degrees, 80% chance of rain.')
        freezing = {'daily': {'weather_code': [3], 'temperature_2m_min': [-0.4], 'temperature_2m_max': [0.3], 'precipitation_probability_max': [0]}}
        with patch.object(config, 'BRIEF_LOCATION', '1,1'), patch.object(weather, '_get', return_value=freezing):
            self.assertEqual(weather.brief_line(), 'Weather: overcast, 0 degrees.')

    def test_dry_day_has_no_rain_clause(self):
        dry = {'daily': {'weather_code': [0], 'temperature_2m_min': [10.0], 'temperature_2m_max': [10.2], 'precipitation_probability_max': [5]}}
        with patch.object(config, 'BRIEF_LOCATION', '1,1'), patch.object(weather, '_get', return_value=dry):
            self.assertEqual(weather.brief_line(), 'Weather: clear, 10 degrees.')


class BriefTests(BriefBase):
    def test_brief_has_weather_and_module_lines_and_survives_their_failures(self):
        with patch.object(config, 'BRIEF_LOCATION', '52.37,4.90'), patch.object(weather, '_get', return_value=FORECAST), \
                patch.object(modules, 'brief_lines', return_value=['3D printer: idle.']):
            text = scheduler.build_brief()
        self.assertIn('Weather: partly cloudy', text)
        self.assertIn('3D printer: idle.', text)
        with patch.object(weather, 'brief_line', side_effect=RuntimeError('x')), patch.object(modules, 'brief_lines', side_effect=RuntimeError('y')):
            self.assertIn('Here is your brief', scheduler.build_brief())

    def test_brief_without_location_has_no_weather(self):
        with patch.object(config, 'BRIEF_LOCATION', ''), patch.object(modules, 'brief_lines', return_value=[]):
            self.assertNotIn('Weather', scheduler.build_brief())

    def test_broken_module_section_is_skipped(self):
        root = Path(self.tmp.name)
        folder = root / 'modules' / 'flaky'
        folder.mkdir(parents=True)
        (folder / 'module.json').write_text(json.dumps({'name': 'flaky'}), encoding='utf-8')
        (folder / 'module.py').write_text('def register(api):\n    api.brief_section(lambda now: 1 / 0)\n    api.brief_section(lambda now: ["Flaky: fine"])\n', encoding='utf-8')
        with patch.object(config, 'PLUGIN_DIR', root):
            modules.reset()
            self.assertEqual(modules.brief_lines(None), ['Flaky: fine'])


class PrinterBriefTests(BriefBase):
    def setUp(self):
        super().setUp()
        self.octo = modules.get('octoprint')
        for target, value in (('OCTOPRINT_URL', 'http://printer.local'), ('OCTOPRINT_API_KEY', 'key')):
            p = patch.object(config, target, value)
            p.start()
            self.addCleanup(p.stop)

    def test_printing_shows_file_progress_and_time_left(self):
        job = {'state': 'Printing', 'job': {'file': {'name': 'cube.gcode'}}, 'progress': {'completion': 42.4, 'printTimeLeft': 1500}}
        with patch.object(self.octo, '_request', return_value=job):
            self.assertEqual(self.octo.brief_lines(), ['3D printer: printing cube.gcode, 42% done, about 25 min left.'])

    def test_idle_and_overnight_result(self):
        stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
        db.execute('INSERT INTO memories(content,kind,source,confidence,created_at,updated_at) VALUES(?,?,?,?,?,?)',
                   ('2026-12-02 03:10: Print finished: cube.gcode (95 min).', 'event', 'event: printer', 0.9, stamp, stamp))
        old = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat(timespec='seconds')
        db.execute('INSERT INTO memories(content,kind,source,confidence,created_at,updated_at) VALUES(?,?,?,?,?,?)',
                   ('2026-11-29 03:10: Print finished: old.gcode (5 min).', 'event', 'event: printer', 0.9, old, old))
        with patch.object(self.octo, '_request', return_value={'state': 'Operational'}):
            lines = self.octo.brief_lines()
        self.assertEqual(lines, ['3D printer: operational.', '3D printer: Print finished: cube.gcode (95 min).'])

    def test_unreachable_or_unconfigured_printer_adds_nothing(self):
        with patch.object(self.octo, '_request', side_effect=RuntimeError('Could not reach OctoPrint')):
            self.assertEqual(self.octo.brief_lines(), [])
        with patch.object(config, 'OCTOPRINT_URL', ''):
            self.assertEqual(self.octo.brief_lines(), [])

    def test_module_off_means_no_printer_line(self):
        with patch.object(config, 'DISABLED_MODULES', {'octoprint'}):
            modules.reset()
            self.assertEqual(modules.brief_lines(None), [])


class TelegramBriefTests(unittest.TestCase):
    def test_brief_event_sends_the_whole_text(self):
        event = {'kind': 'brief.ready', 'title': 'Your morning brief is ready', 'body': 'Good morning.', 'data': {'text': 'Good morning.\n\nCalendar: nothing scheduled.'}}
        self.assertEqual(telegram._event_message(event), 'Good morning.\n\nCalendar: nothing scheduled.')

    def test_other_events_keep_title_and_body(self):
        self.assertEqual(telegram._event_message({'kind': 'task.done', 'title': 'Done', 'body': 'x'}), 'Done\nx')
        self.assertEqual(telegram._event_message({'kind': 'task.done', 'title': 'Done', 'body': ''}), 'Done')
        self.assertEqual(telegram._event_message({'kind': 'brief.ready', 'title': 'T', 'body': 'B', 'data': {}}), 'T\nB')


if __name__ == '__main__':
    unittest.main()
