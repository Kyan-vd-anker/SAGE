import tempfile
import unittest
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from sage import config, db, modules, offers


def local(hour, minute=0, days_ago=0):
    base = datetime.now().astimezone().replace(hour=hour, minute=minute, second=0, microsecond=0)
    return base - timedelta(days=days_ago)


class OffersBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'test.db', VAULT=root / 'vault', WORKSPACE=root / 'workspace')
        p.start()
        self.addCleanup(p.stop)
        db.init()
        guard = patch.object(urllib.request, 'urlopen', side_effect=AssertionError('network access in a test'))
        guard.start()
        self.addCleanup(guard.stop)
        modules.reset()
        self.addCleanup(modules.reset)

    def add(self, kind='k', key=None, status='pending', when=None):
        stamp = (when or datetime.now().astimezone()).astimezone().isoformat(timespec='seconds')
        return db.execute('INSERT INTO offers(kind,key,text,action,status,important,created_at,answered_at) VALUES(?,?,?,?,?,0,?,?)',
                          (kind, key or f'{kind}:{stamp}:{status}', 'text', 'do it', status, stamp, stamp if status != 'pending' else ''))


class LimiterTests(OffersBase):
    def test_daily_cap_counts_since_local_midnight(self):
        noon = local(12)
        self.add(key='a', when=local(0, 1)); self.add(key='b', when=local(9))
        self.assertFalse(offers.allowed('k', 'c', noon))
        db.execute('DELETE FROM offers')
        self.add(key='a', when=local(23, 59, days_ago=1)); self.add(key='b', when=local(9))
        self.assertTrue(offers.allowed('k', 'c', noon))

    def test_quiet_hours(self):
        for hour, minute, quiet in ((23, 0, True), (7, 59, True), (8, 0, False), (21, 59, False)):
            self.assertEqual(offers.in_quiet_hours(local(hour, minute)), quiet, (hour, minute))
        with patch.object(config, 'OFFERS_QUIET', '1-5'):
            self.assertTrue(offers.in_quiet_hours(local(3)))
            self.assertFalse(offers.in_quiet_hours(local(23)))

    def test_same_key_never_repeats(self):
        self.add(key='same', status='accepted', when=local(9, days_ago=30))
        self.assertFalse(offers.allowed('other', 'same', local(12)))

    def test_decline_snoozes_kind_for_three_days(self):
        self.add(kind='tests', key='t1', status='declined', when=local(9, days_ago=2))
        self.assertFalse(offers.allowed('tests', 't2', local(12)))
        self.assertTrue(offers.allowed('model', 't2', local(12)))
        db.execute('DELETE FROM offers')
        self.add(kind='tests', key='t1', status='declined', when=local(9, days_ago=4))
        self.assertTrue(offers.allowed('tests', 't2', local(12)))

    def test_three_declines_in_a_row_mutes_the_kind(self):
        for i in range(3):
            self.add(kind='tests', key=f'd{i}', status='declined', when=local(9, days_ago=10 + i))
        self.assertFalse(offers.allowed('tests', 'new', local(12)))

    def test_accept_resets_the_mute(self):
        for i in range(3):
            self.add(kind='tests', key=f'd{i}', status='declined', when=local(9, days_ago=20 + i))
        self.add(kind='tests', key='yes', status='accepted', when=local(9, days_ago=10))
        self.assertTrue(offers.allowed('tests', 'new', local(12)))


def memory(source, text, hours_ago=1):
    stamp = (datetime.now().astimezone() - timedelta(hours=hours_ago)).astimezone().isoformat(timespec='seconds')
    return db.execute('INSERT INTO memories(content,kind,source,confidence,created_at,updated_at) VALUES(?,?,?,?,?,?)', (text, 'event', source, 0.9, stamp, stamp))


class RuleTests(OffersBase):
    def kinds(self, rule):
        return [c['kind'] for c in rule(datetime.now().astimezone())]

    def test_commits_without_tests(self):
        for i in range(3):
            memory('event: commit', f'Commit {i}')
        self.assertEqual(self.kinds(offers.commits_without_tests), [])
        memory('event: commit', 'Commit 3')
        self.assertEqual(self.kinds(offers.commits_without_tests), ['tests'])
        memory('event: test', 'Test run passed')
        self.assertEqual(self.kinds(offers.commits_without_tests), [])

    def test_repeated_print_failures(self):
        memory('event: printer', 'Print failed: a.gcode', hours_ago=30)
        self.assertEqual(self.kinds(offers.repeated_print_failures), [])
        memory('event: printer', 'Print failed: b.gcode', hours_ago=100)
        memory('event: printer', 'Print finished: c.gcode', hours_ago=2)
        self.assertEqual(self.kinds(offers.repeated_print_failures), ['printer'])

    def test_part_without_model(self):
        memory('event: workshop', 'Workshop note: need a bracket for the tether', hours_ago=5)
        found = offers.part_without_model(datetime.now().astimezone())
        self.assertEqual([c['kind'] for c in found], ['model'])
        self.assertIn('bracket', found[0]['text'])
        db.execute("INSERT INTO openscad_designs(project_id,title,created_at,updated_at) VALUES(NULL,'Bracket',?,?)", (db.now(), db.now()))
        self.assertEqual(self.kinds(offers.part_without_model), [])

    def test_unrelated_note_makes_no_offer(self):
        memory('event: workshop', 'Workshop note: soldered the battery leads', hours_ago=5)
        self.assertEqual(self.kinds(offers.part_without_model), [])


class WordTests(OffersBase):
    cand = {'kind': 'k', 'key': 'x', 'text': 'Plain text.', 'action': 'a', 'important': False}

    def test_word_falls_back(self):
        for bad in (RuntimeError('down'), '', 'x' * 300):
            with patch.object(offers.llm, 'chat', side_effect=bad if isinstance(bad, Exception) else None, return_value=bad):
                self.assertEqual(offers.word(self.cand), 'Plain text.')

    def test_word_uses_the_model_sentence(self):
        with patch.object(offers.llm, 'chat', return_value='  Shall I help?\n'):
            self.assertEqual(offers.word(self.cand), 'Shall I help?')


class ModuleHookTests(OffersBase):
    def test_a_broken_rule_does_not_stop_the_others(self):
        root = Path(self.tmp.name)
        for name, body in (('bad', 'api.offer_rule(lambda now: 1 / 0)'),
                           ('good', "api.offer_rule(lambda now: [{'kind': 'g', 'key': 'g1', 'text': 't', 'action': 'a', 'important': False}])")):
            folder = root / 'modules' / name
            folder.mkdir(parents=True)
            (folder / 'module.json').write_text('{"name": "%s"}' % name, encoding='utf-8')
            (folder / 'module.py').write_text(f'def register(api):\n    {body}\n', encoding='utf-8')
        with patch.object(config, 'PLUGIN_DIR', root):
            modules.reset()
            self.assertEqual([c['key'] for c in modules.offer_candidates(None)], ['g1'])


if __name__ == '__main__':
    unittest.main()
