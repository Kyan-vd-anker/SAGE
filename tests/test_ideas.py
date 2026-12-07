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
           "import requests", "import ctypes", "import smtplib", "import ftplib"]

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


if __name__ == '__main__':
    unittest.main()
