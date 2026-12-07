import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from sage import commands, config, db, events, nudges, parts, recall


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

    def test_recordings_aliases_open_the_recordings_page(self):
        for phrase in ('show me recordings', 'open the meetings', 'go to recording'):
            commands.handle(phrase)
            self.assertEqual(events.recent()[0]['data']['page'], 'recordings', phrase)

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


def add_part(name, qty, reorder=0, location='Drawer 2'):
    db.execute('INSERT INTO inventory_items(part_number,name,quantity,unit,location,reorder_level,updated_at,created_at) VALUES(?,?,?,?,?,?,?,?)',
               ('', name, qty, 'each', location, reorder, db.now(), db.now()))


class Parts(Base):
    def test_have_and_howmany(self):
        add_part('M3 screw', 120)
        add_part('10k resistor', 0)
        self.assertIn('120 each of M3 screw in Drawer 2', commands.handle('do I have any M3 screws left?') or commands.handle('do I have M3 screw'))
        self.assertIn('120', commands.handle('how many M3 screw do I have'))
        self.assertIn('out of 10k resistor', commands.handle('do I have a 10k resistor?'))
        self.assertIsNone(commands.handle('do I have a meeting tomorrow'))

    def test_bom_status_reports_shortage(self):
        add_part('M3 screw', 4)
        folder = config.DATA / 'engineering' / 'assets'
        folder.mkdir(parents=True)
        (folder / 'bom.csv').write_text('part number,description,quantity\n,M3 screw,10\n,Bearing,2\n', encoding='utf-8')
        db.execute("INSERT INTO engineering_assets(project_id,name,stored_name,extension,size_bytes,sha256,created_at) VALUES(?,?,?,?,?,?,?)",
                   (self.pid, 'bom.csv', 'bom.csv', '.csv', 1, 'x', db.now()))
        short = {x['name']: x['shortage'] for x in parts.status(self.pid)['shortages']}
        self.assertEqual(short, {'M3 screw': 6, 'Bearing': 2})

    def test_low_stock_command_and_nudge(self):
        add_part('M4 nut', 3, reorder=10)
        add_part('M3 screw', 120, reorder=10)
        self.assertIn('M4 nut', commands.handle("what's running low"))
        nudges._sent.clear()
        with patch.object(nudges, '_quiet', return_value=False), patch.object(nudges, 'event_soon', return_value=[]):
            self.assertEqual(nudges.tick(datetime.now().astimezone().replace(hour=12)), 1)
        self.assertIn('M4 nut', events.recent()[-1]['title'])


class Recall(Base):
    def setUp(self):
        super().setUp()
        recall._shown.clear()
        db.execute("INSERT INTO failure_lessons(title,symptom,cause,fix,lesson,created_at,updated_at) VALUES('Stepper skipping','Stepper motor skipping steps under load','Too much current','Raise the driver current to 1.2 A','',?,?)", (db.now(), db.now()))

    def test_matching_text_surfaces_fix_once(self):
        recall.surface('the stepper motor keeps skipping steps again')
        recall.surface('the stepper motor keeps skipping steps again')
        nudge = [e for e in events.recent() if e['kind'] == 'nudge']
        self.assertEqual(len(nudge), 1)
        self.assertIn('Raise the driver current', nudge[0]['title'])

    def test_unrelated_text_is_silent(self):
        recall.surface('the printer bed is not heating up today')
        self.assertEqual([e for e in events.recent() if e['kind'] == 'nudge'], [])

    def test_where_was_i(self):
        self.assertIn('nothing to pick up', commands.handle('where was I'))
        commands.handle('log to nozzle: drilled the 0.4 mm hole')
        db.execute("INSERT INTO tasks(project_id,title,status,created_at) VALUES(?,?,?,?)", (self.pid, 'Test flow rate', 'todo', db.now()))
        reply = commands.handle('pick up where I left off')
        self.assertIn('Nozzle test', reply)
        self.assertIn('Drilled the 0.4 mm hole', reply)
        self.assertIn('Test flow rate', reply)
        self.assertEqual(events.recent()[-1]['data']['page'], 'workshop')


if __name__ == '__main__':
    unittest.main()
