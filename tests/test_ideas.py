import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sage import config, db, telegram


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


if __name__ == '__main__':
    unittest.main()
