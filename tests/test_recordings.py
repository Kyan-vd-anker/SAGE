import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sage import config, db, events, jobs, llm, recordings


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


MP3 = b'ID3' + b'\0' * 5000


def upload(data=MP3, name='Team.mp3', title='Team meeting', kind='meeting', length=None):
    return recordings.save_upload(io.BytesIO(data), len(data) if length is None else length, name, title, kind)


class Upload(Base):
    def test_upload_streams_to_disk_and_queues_a_job(self):
        rid = upload()
        row = recordings.get(rid)
        self.assertEqual((row['status'], row['kind'], row['title']), ('uploaded', 'meeting', 'Team meeting'))
        self.assertEqual((recordings.audio_dir() / f'{rid}.mp3').read_bytes(), MP3)
        self.assertEqual([p.name for p in recordings.audio_dir().iterdir()], [f'{rid}.mp3'])
        job = db.rows("SELECT kind,checkpoint,result FROM jobs WHERE kind='recording'")
        self.assertEqual(len(job), 1)
        self.assertEqual(json.loads(job[0]['checkpoint'] if job[0]['checkpoint'].startswith('{') else job[0]['result'])['recording_id'], rid)

    def test_short_body_leaves_nothing(self):
        with self.assertRaises(ValueError):
            upload(MP3[:100], length=len(MP3))
        self.assertEqual(db.rows('SELECT id FROM recordings'), [])
        self.assertEqual(list(recordings.audio_dir().iterdir()), [])
        self.assertEqual(db.rows("SELECT id FROM jobs WHERE kind='recording'"), [])

    def test_names_and_types(self):
        rid = upload(name='../../x.mp3')
        self.assertTrue((recordings.audio_dir() / f'{rid}.mp3').is_file())
        for name in ('notes.txt', 'a.exe'):
            with self.assertRaises(ValueError):
                upload(name=name)
        with self.assertRaises(ValueError):
            upload(b'MZ' + b'\0' * 5000, name='fake.mp3')

    def test_header_check_accepts_the_common_formats(self):
        heads = {'a.m4a': b'\0\0\0\x20ftypM4A ' + b'\0' * 100, 'a.wav': b'RIFF\0\0\0\0WAVEfmt ' + b'\0' * 100, 'a.ogg': b'OggS' + b'\0' * 100,
                 'a.flac': b'fLaC' + b'\0' * 100, 'a.webm': b'\x1a\x45\xdf\xa3' + b'\0' * 100, 'a.aac': b'\xff\xf1' + b'\0' * 100,
                 'a.mp3': b'\xff\xfb' + b'\0' * 100}
        for name, data in heads.items():
            self.assertTrue(recordings.get(upload(data, name=name)), name)

    def test_size_limits(self):
        for length in (0, recordings.MAX_BYTES + 1):
            with self.assertRaises(ValueError):
                upload(length=length)
        self.assertEqual(db.rows('SELECT id FROM recordings'), [])

    def test_delete_removes_audio_and_row(self):
        rid = upload()
        self.assertTrue(recordings.delete(rid))
        self.assertIsNone(recordings.get(rid))
        self.assertEqual(list(recordings.audio_dir().iterdir()), [])
        self.assertFalse(recordings.delete(rid))

    def test_listing_is_newest_first_and_lighter_than_get(self):
        first, second = upload(title='one'), upload(title='two')
        items = recordings.listing()
        self.assertEqual([i['id'] for i in items], [second, first])
        self.assertNotIn('transcript_json', items[0])
        self.assertFalse(items[0]['has_result'])


if __name__ == '__main__':
    unittest.main()
