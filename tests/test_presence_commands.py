import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from sage import commands, config, db, events, nudges


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'test.db', VAULT=root / 'vault', WORKSPACE=root / 'workspace')
        p.start()
        self.addCleanup(p.stop)
        config.VAULT.mkdir()
        db.init()
        self.pid = db.execute("INSERT INTO projects(name,description,status,priority,created_at) VALUES('Nozzle test','', 'active','medium',?)", (db.now(),))


class ShowMe(Base):
    def test_known_page_publishes_navigate(self):
        self.assertEqual(commands.handle('show me the BOM'), 'Opening BOM.')
        got = events.recent()
        self.assertEqual((got[0]['kind'], got[0]['data']['page']), ('ui.navigate', 'bom'))

    def test_unknown_name_falls_through(self):
        self.assertIsNone(commands.handle('show me the sunset'))


class BenchLog(Base):
    def test_log_to_project_with_measurements(self):
        reply = commands.handle('log to nozzle: measured 4.2 mm and 12 V')
        self.assertIn('Nozzle test', reply)
        row = db.rows('SELECT * FROM workshop_entries')[0]
        self.assertEqual((row['project_id'], row['measurements']), (self.pid, '4.2 mm, 12 V'))
        self.assertTrue((config.VAULT / f"Workshop Entry {row['id']}.md").exists())

    def test_log_it_trailing_form(self):
        commands.handle('measured 4.2 mm, log it to the nozzle project')
        self.assertEqual(db.rows('SELECT project_id FROM workshop_entries')[0]['project_id'], self.pid)

    def test_unknown_project_logs_nothing(self):
        self.assertIn('did not log', commands.handle('log to rocket: hello there'))
        self.assertEqual(db.rows('SELECT id FROM workshop_entries'), [])


class Nudges(Base):
    def setUp(self):
        super().setUp()
        nudges._sent.clear()

    def test_finished_print_nudges_once(self):
        db.execute("INSERT INTO memories(content,source,created_at,updated_at) VALUES('Print benchy finished',?,?,?)", ('event: printer', db.now(), db.now()))
        now = datetime.now().astimezone().replace(hour=12)
        with patch.object(nudges, '_quiet', return_value=False), patch.object(nudges, 'event_soon', return_value=[]):
            self.assertEqual(nudges.tick(now), 1)
            self.assertEqual(nudges.tick(now + timedelta(minutes=1)), 0)

    def test_quiet_hours_silence(self):
        db.execute("INSERT INTO memories(content,source,created_at,updated_at) VALUES('Print benchy finished',?,?,?)", ('event: printer', db.now(), db.now()))
        with patch.object(nudges, '_quiet', return_value=True):
            self.assertEqual(nudges.tick(), 0)


if __name__ == '__main__':
    unittest.main()
