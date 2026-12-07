import ast
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from sage import config, db, ideas, telegram, tools


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'test.db', VAULT=root / 'vault', WORKSPACE=root / 'workspace', PLUGIN_DIR=root / 'plugins')
        p.start()
        self.addCleanup(p.stop)
        config.VAULT.mkdir()
        db.init()


class TelegramFilter(unittest.TestCase):
    def test_task_done_started_and_plan_created_are_silent(self):
        for kind in ('task.done', 'task.started', 'plan.created'):
            self.assertFalse(telegram.should_send({'kind': kind, 'level': 'success'}), kind)

    def test_project_finished_blockers_and_your_turn_still_sent(self):
        self.assertTrue(telegram.should_send({'kind': 'project.completed', 'level': 'success'}))
        self.assertTrue(telegram.should_send({'kind': 'task.blocked', 'level': 'warning'}))
        self.assertTrue(telegram.should_send({'kind': 'task.needs_you', 'level': 'warning'}))


class PluginCodeCheck(unittest.TestCase):
    BAD = ["eval('1')", "exec('x')", "compile('x','f','exec')", "__import__('os')", "import subprocess", "import subprocess as s",
           "from os import system", "import os\nos.system('x')", "import socket", "import urllib.request", "from http import client",
           "import requests", "import ctypes", "import smtplib", "import ftplib", "import importlib", "import os\nos.popen('x')",
           "import os\nx = os.environ", "from os import environ", "getattr(__builtins__, 'open')", "x = ().__class__.__bases__", "import sage.db",
           "import sqlite3"]

    def test_banned_constructs_rejected(self):
        for source in self.BAD:
            with self.assertRaises(ValueError, msg=source):
                tools.check_plugin_code(ast.parse(source))

    def test_clean_plugin_passes(self):
        source = "import json, math\nfrom pathlib import Path\n\ndef run(arguments, context):\n    return {'x': math.pi}\n"
        tools.check_plugin_code(ast.parse(source))


def _ago(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec='seconds')


def seed(kind='big', title='Some idea', topic='misc', status='pending', created=0, answered=None, why='because'):
    return db.execute('INSERT INTO ideas(kind,title,why,topic,status,created_at,answered_at) VALUES(?,?,?,?,?,?,?)',
                      (kind, title, why, topic, status, _ago(created), _ago(answered if answered is not None else created) if status != 'pending' else ''))


class IdeaStore(Base):
    def test_declined_and_failed_topics_blocked_30_days_ignored_14(self):
        for status, days_in, days_out, window in (('declined', 29, 31, 30), ('failed', 29, 31, 30), ('ignored', 13, 15, 14)):
            topic_in, topic_out = f'{status}-in', f'{status}-out'
            seed(topic=topic_in, status=status, created=days_in, title='alpha beta')
            seed(topic=topic_out, status=status, created=days_out, title='alpha beta')
            self.assertTrue(ideas.is_blocked('zzzz yyyy', topic_in), (status, days_in))
            self.assertFalse(ideas.is_blocked('zzzz yyyy', topic_out), (status, days_out))

    def test_pending_and_approved_never_repeat(self):
        seed(topic='units', status='pending')
        seed(topic='labels', status='approved', created=400)
        seed(topic='bom', status='built', created=400)
        for topic in ('units', 'labels', 'bom'):
            self.assertTrue(ideas.is_blocked('zzzz yyyy', topic))

    def test_reworded_title_is_blocked(self):
        seed(title='Add a unit converter plugin', topic='units', status='declined', created=2)
        self.assertTrue(ideas.is_blocked('Unit converter plugin to add', 'conversion'))
        self.assertFalse(ideas.is_blocked('Camera focus helper', 'camera'))

    def test_expire_pending_marks_older_than_24h_ignored(self):
        old, fresh = seed(status='pending', created=2), seed(status='pending', created=0)
        db.execute('UPDATE ideas SET created_at=? WHERE id=?', (_ago(0.5), fresh))
        ideas.expire_pending()
        status = {r['id']: r['status'] for r in db.rows('SELECT id,status FROM ideas')}
        self.assertEqual((status[old], status[fresh]), ('ignored', 'pending'))

    def test_taste_returns_latest_ten_each(self):
        for n in range(12):
            seed(title=f'liked {n}', status='approved', created=20 - n)
            seed(title=f'disliked {n}', status='declined', created=20 - n)
        taste = ideas.taste()
        self.assertEqual((len(taste['liked']), len(taste['disliked'])), (10, 10))
        self.assertEqual(taste['liked'][0], 'liked 11')


GOOD = ('{"small": {"name": "unit_convert", "purpose": "Convert mm to inches and back", "why": "You asked twice", "topic": "units"},'
        ' "big": [{"title": "Voice CAD edits", "why": "hands free", "topic": "cad"}, {"title": "Parts scanner", "why": "faster stock", "topic": "scan"},'
        ' {"title": "Wall display", "why": "glanceable", "topic": "wall"}, {"title": "Fourth idea", "why": "too many", "topic": "extra"}]}')


class DailyJob(Base):
    def setUp(self):
        super().setUp()
        self.sent = []
        for target, value in (('can_notify_ideas', lambda: True), ('notify_ideas', lambda text, buttons: self.sent.append((text, buttons)) or True)):
            p = patch.object(telegram, target, value, create=True)
            p.start()
            self.addCleanup(p.stop)
        db.execute("INSERT INTO messages(role,content,created_at) VALUES('user','can you convert 25 mm to inches',?)", (db.now(),))

    def run_with(self, reply):
        with patch.object(ideas.llm, 'chat', return_value=reply):
            return ideas.run_daily()

    def test_valid_reply_stores_and_sends_one_plugin_and_big_list(self):
        self.assertEqual(self.run_with(GOOD), 2)
        kinds = [r['kind'] for r in db.rows('SELECT kind FROM ideas ORDER BY id')]
        self.assertEqual(kinds, ['plugin', 'big', 'big', 'big'])
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(len(self.sent[1][1]), 3)

    def test_fenced_json_is_parsed(self):
        self.assertEqual(ideas.parse('```json\n' + GOOD + '\n```')['small']['name'], 'unit_convert')

    def test_prose_reply_stores_nothing(self):
        self.assertEqual(self.run_with('Sorry, I have no ideas today.'), 0)
        self.assertEqual(db.rows('SELECT id FROM ideas'), [])

    def test_blocked_topic_dropped(self):
        seed(topic='units', status='declined', created=3, title='old')
        self.run_with(GOOD)
        self.assertEqual([r['kind'] for r in db.rows("SELECT kind FROM ideas WHERE status='pending'")], ['big', 'big', 'big'])

    def test_not_paired_or_quiet_calls_no_model_and_stores_nothing(self):
        with patch.object(telegram, 'can_notify_ideas', lambda: False), patch.object(ideas.llm, 'chat') as chat:
            self.assertEqual(ideas.run_daily(), 0)
        chat.assert_not_called()
        self.assertEqual(db.rows('SELECT id FROM ideas'), [])

    def test_send_failure_removes_the_stored_ideas(self):
        with patch.object(telegram, 'notify_ideas', lambda text, buttons: False):
            self.assertEqual(self.run_with(GOOD), 0)
        self.assertEqual(db.rows('SELECT id FROM ideas'), [])

    def test_disabled_by_env(self):
        with patch.object(ideas, 'ENABLED', False), patch.object(ideas.llm, 'chat') as chat:
            self.assertEqual(ideas.run_daily(), 0)
        chat.assert_not_called()

    def test_small_plugin_needs_evidence(self):
        db.execute('DELETE FROM messages')
        self.run_with(GOOD)
        self.assertNotIn('plugin', [r['kind'] for r in db.rows('SELECT kind FROM ideas')])

    def test_scheduler_has_daily_ideas_entry(self):
        from sage import scheduler
        self.assertIn('ideas', scheduler.ACTIONS)
        self.assertIn(('Daily ideas', 'daily@17:30', 'ideas', {'catchup_minutes': 120}), scheduler.DEFAULTS)


class IdeaAnswers(Base):
    def setUp(self):
        super().setUp()
        self.told = []
        p = patch.object(telegram, 'notify_text', lambda text: self.told.append(text) or True)
        p.start()
        self.addCleanup(p.stop)

    def test_approve_big_sets_approved(self):
        idea = seed(status='pending')
        self.assertIn('list', ideas.approve(idea))
        self.assertEqual(db.rows('SELECT status FROM ideas')[0]['status'], 'approved')

    def test_decline_sets_declined_and_blocks_topic(self):
        idea = seed(status='pending', topic='cad')
        ideas.decline(idea)
        self.assertEqual(db.rows('SELECT status FROM ideas')[0]['status'], 'declined')
        self.assertTrue(ideas.is_blocked('zzzz yyyy', 'cad'))

    def test_approve_plugin_builds_once_and_reports(self):
        idea = seed(kind='plugin', title='unit convert', status='pending', topic='units', why='Convert mm to inches')
        db.execute("UPDATE ideas SET plugin_name='unit_convert' WHERE id=?", (idea,))
        with patch.object(tools, '_create_plugin', return_value={}) as build:
            ideas.approve(idea)
            with self.assertRaises(ValueError):
                ideas.approve(idea)
            ideas.wait_for_builds()
        build.assert_called_once()
        self.assertEqual(build.call_args[0][0]['name'], 'unit_convert')
        self.assertEqual(db.rows('SELECT status FROM ideas')[0]['status'], 'built')
        self.assertIn('Built and enabled unit_convert', self.told[-1])

    def test_decline_after_approve_is_refused(self):
        idea = seed(status='pending')
        ideas.approve(idea)
        with self.assertRaises(ValueError):
            ideas.decline(idea)

    def test_build_error_marks_failed_and_tells_you(self):
        idea = seed(kind='plugin', status='pending', topic='units')
        db.execute("UPDATE ideas SET plugin_name='unit_convert' WHERE id=?", (idea,))
        with patch.object(tools, '_create_plugin', side_effect=ValueError("Plugin 'unit_convert' already exists")):
            ideas.approve(idea)
            ideas.wait_for_builds()
        self.assertEqual(db.rows('SELECT status FROM ideas')[0]['status'], 'failed')
        self.assertIn('already exists', self.told[-1])

    def test_callback_routes_ia_and_id(self):
        first, second = seed(status='pending'), seed(status='pending', topic='other', title='another thing')
        replies = []
        callback = lambda data: {'id': 'c', 'data': data, 'message': {'chat': {'id': 42, 'type': 'private'}}}
        with patch.object(telegram, '_setting', lambda key, default='': '42'), patch.object(telegram, '_answer_callback', lambda *a: None), \
                patch.object(telegram, '_send', lambda cid, text, markup=None: replies.append(text)):
            telegram._handle_callback(callback(f'ia:{first}'))
            telegram._handle_callback(callback(f'id:{second}'))
        status = {r['id']: r['status'] for r in db.rows('SELECT id,status FROM ideas')}
        self.assertEqual((status[first], status[second]), ('approved', 'declined'))
        self.assertEqual(len(replies), 2)


class IdeaRoute(Base):
    def test_route_lists_only_approved_big_ideas(self):
        seed(title='Wall display', status='approved')
        seed(title='Declined one', status='declined', topic='x')
        seed(kind='plugin', title='A plugin', status='approved', topic='y')
        seed(title='Still pending', status='pending', topic='z')
        from sage import routes
        handled, value = routes.get('/api/ideas', {})
        self.assertTrue(handled)
        self.assertEqual([i['title'] for i in value['ideas']], ['Wall display'])


if __name__ == '__main__':
    unittest.main()
