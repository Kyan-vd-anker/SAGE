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


if __name__ == '__main__':
    unittest.main()
