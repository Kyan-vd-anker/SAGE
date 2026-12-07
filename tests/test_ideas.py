import ast
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sage import config, db, telegram, tools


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


if __name__ == '__main__':
    unittest.main()
