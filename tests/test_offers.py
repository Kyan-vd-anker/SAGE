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
        self.add(kind='x', key='a', when=local(0, 1)); self.add(kind='y', key='b', when=local(9))
        self.assertFalse(offers.allowed('k', 'c', noon))
        db.execute('DELETE FROM offers')
        self.add(kind='x', key='a', when=local(23, 59, days_ago=1)); self.add(kind='y', key='b', when=local(9))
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


class CooldownTests(OffersBase):
    def test_same_kind_waits_two_days_even_after_an_accept_or_an_ignore(self):
        for status in ('accepted', 'pending'):
            db.execute('DELETE FROM offers')
            self.add(kind='printer', key='printfail:1', status=status, when=local(9, days_ago=1))
            self.assertFalse(offers.allowed('printer', 'printfail:2', local(12)), status)
        db.execute('DELETE FROM offers')
        self.add(kind='printer', key='printfail:1', status='accepted', when=local(9, days_ago=3))
        self.assertTrue(offers.allowed('printer', 'printfail:2', local(12)))


def memory(source, text, hours_ago=1):
    stamp = (datetime.now().astimezone() - timedelta(hours=hours_ago)).astimezone().isoformat(timespec='seconds')
    return db.execute('INSERT INTO memories(content,kind,source,confidence,created_at,updated_at) VALUES(?,?,?,?,?,?)', (text, 'event', source, 0.9, stamp, stamp))


class RuleTests(OffersBase):
    def kinds(self, rule):
        return [c['kind'] for c in rule(datetime.now().astimezone())]

    def test_commits_without_tests(self):
        for i in range(3):
            memory('event: commit', f'Commit in sage: change {i} (abc123{i}).')
        self.assertEqual(self.kinds(offers.commits_without_tests), [])
        memory('event: commit', 'Commit in sage: change 3 (abc1233).')
        self.assertEqual(self.kinds(offers.commits_without_tests), ['tests'])
        memory('event: commit', 'Commit in sage: add tests for the limiter (abc1234).')
        self.assertEqual(self.kinds(offers.commits_without_tests), [])

    def test_a_burst_memory_counts_all_its_commits(self):
        memory('event: commit', '12 commits in sage, latest: fix a; fix b.')
        found = offers.commits_without_tests(datetime.now().astimezone())
        self.assertEqual([c['kind'] for c in found], ['tests'])
        self.assertIn('12 commits', found[0]['text'])

    def test_old_commits_that_were_only_logged_now_do_not_count(self):
        old = (datetime.now() - timedelta(days=5)).strftime('%Y-%m-%d %H:%M')
        for i in range(5):
            memory('event: commit', f'{old}: Commit in sage: change {i} (abc123{i}).')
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


CAND = {'kind': 'tests', 'key': 'k1', 'text': 'Want tests?', 'action': 'write tests', 'important': False}
NOON = local(12)


class TickTests(OffersBase):
    def setUp(self):
        super().setUp()
        for target in ('notify_offer',):
            p = patch.object(offers.telegram, target, return_value=False)
            p.start()
            self.addCleanup(p.stop)

    def cands(self, n):
        return [dict(CAND, key=f'k{i}', kind=f'kind{i}') for i in range(n)]

    def test_tick_delivers_one_and_respects_the_cap(self):
        with patch.object(offers, 'RULES', [lambda now: self.cands(3)]), patch.object(offers, 'word', side_effect=lambda c: c['text']):
            self.assertEqual([offers.tick(NOON) for _ in range(4)], [1, 1, 0, 0])
        self.assertEqual(len(offers.pending()), 2)

    def test_tick_quiet_and_disabled(self):
        with patch.object(offers, 'RULES', [lambda now: self.cands(1)]), patch.object(offers, 'word', side_effect=lambda c: c['text']):
            self.assertEqual(offers.tick(local(23)), 0)
            with patch.object(config, 'OFFERS_ENABLED', False):
                self.assertEqual(offers.tick(NOON), 0)
        self.assertEqual(offers.pending(), [])

    def test_dashboard_gets_the_offer_when_telegram_is_unavailable(self):
        with patch.object(offers, 'RULES', [lambda now: self.cands(1)]), patch.object(offers, 'word', side_effect=lambda c: c['text']),                 patch.object(offers.telegram, 'notify_offer', side_effect=RuntimeError('no chat')):
            self.assertEqual(offers.tick(NOON), 1)
        self.assertEqual(len(offers.pending()), 1)
        self.assertTrue(db.rows("SELECT 1 FROM events WHERE kind='offer.ready'"))

    def test_a_broken_rule_does_not_stop_the_others(self):
        with patch.object(offers, 'RULES', [lambda now: 1 / 0, lambda now: self.cands(1)]), patch.object(offers, 'word', side_effect=lambda c: c['text']):
            self.assertEqual(offers.tick(NOON), 1)

    def test_accept_creates_one_sage_task(self):
        with patch.object(offers, 'RULES', [lambda now: [CAND]]), patch.object(offers, 'word', side_effect=lambda c: c['text']):
            offers.tick(NOON)
        oid = offers.pending()[0]['id']
        offers.accept(oid)
        tasks = db.rows('SELECT title,assignee,description FROM tasks')
        self.assertEqual([(t['assignee'], t['description']) for t in tasks], [('sage', 'write tests')])
        self.assertEqual(db.rows('SELECT status FROM offers WHERE id=?', (oid,))[0]['status'], 'accepted')
        with self.assertRaises(ValueError):
            offers.accept(oid)
        with self.assertRaises(ValueError):
            offers.decline(oid)
        self.assertEqual(len(db.rows('SELECT 1 FROM tasks')), 1)

    def test_decline_then_same_key_is_not_offered_again(self):
        with patch.object(offers, 'RULES', [lambda now: [CAND]]), patch.object(offers, 'word', side_effect=lambda c: c['text']):
            offers.tick(NOON)
            offers.decline(offers.pending()[0]['id'])
            self.assertEqual(offers.tick(NOON), 0)

    def test_a_failing_task_leaves_the_offer_pending_and_retryable(self):
        with patch.object(offers, 'RULES', [lambda now: [CAND]]), patch.object(offers, 'word', side_effect=lambda c: c['text']):
            offers.tick(NOON)
        oid = offers.pending()[0]['id']
        with patch.object(offers.planner, 'create_task', side_effect=ValueError('too many tasks')):
            with self.assertRaises(ValueError):
                offers.accept(oid)
        self.assertEqual([o['id'] for o in offers.pending()], [oid])
        offers.accept(oid)
        self.assertEqual(len(db.rows('SELECT 1 FROM tasks')), 1)

    def test_two_accepts_at_once_make_one_task(self):
        import threading
        with patch.object(offers, 'RULES', [lambda now: [CAND]]), patch.object(offers, 'word', side_effect=lambda c: c['text']):
            offers.tick(NOON)
        oid = offers.pending()[0]['id']
        results = []

        def go():
            try:
                offers.accept(oid); results.append('ok')
            except ValueError:
                results.append('refused')
        threads = [threading.Thread(target=go) for _ in range(4)]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(sorted(results), ['ok', 'refused', 'refused', 'refused'])
        self.assertEqual(len(db.rows('SELECT 1 FROM tasks')), 1)

    def test_accepted_offer_gets_the_right_kind_and_its_own_project(self):
        with patch.object(offers, 'RULES', [lambda now: [dict(CAND, kind='model', key='m1', text='Model it?')]]), patch.object(offers, 'word', side_effect=lambda c: c['text']):
            offers.tick(NOON)
        offers.accept(offers.pending()[0]['id'])
        task = db.rows('SELECT t.kind,p.name FROM tasks t JOIN projects p ON p.id=t.project_id')[0]
        self.assertEqual((task['kind'], task['name']), ('design', 'Sage offers'))

    def test_tick_in_the_background_never_blocks_the_clock(self):
        import threading
        gate, started = threading.Event(), threading.Event()
        with patch.object(offers, 'tick', side_effect=lambda: (started.set(), gate.wait(5))):
            offers.tick_in_background()
            self.assertTrue(started.wait(2))
            offers.tick_in_background()      # a second call while the first is still running is a no-op
            gate.set()

    def test_wording_uses_the_fast_model(self):
        with patch.object(offers.llm, 'chat', return_value='Shall I?') as chat:
            offers.word(CAND)
        self.assertEqual(chat.call_args.kwargs.get('model'), offers.llm.MODEL)

    def test_unknown_id_raises(self):
        for fn in (offers.accept, offers.decline):
            with self.assertRaises(ValueError):
                fn(999)


class RouteTests(OffersBase):
    def test_list_and_answer_over_the_routes(self):
        from sage import routes
        self.add(key='r1')
        handled, value = routes.get('/api/offers', {})
        self.assertTrue(handled)
        oid = value['offers'][0]['id']
        with patch.object(offers.planner, 'create_task', return_value={}):
            handled, value = routes.post('/api/offers/%d/accept' % oid, {})
        self.assertTrue(handled)
        self.assertEqual(offers.pending(), [])


if __name__ == '__main__':
    unittest.main()
