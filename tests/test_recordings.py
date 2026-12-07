import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from sage import config, db, events, jobs, llm, planner, recordings, server, voice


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


def seg(start, text='word ' * 8):
    return {'start': float(start), 'end': float(start) + 5, 'text': text.strip()}


class Pipeline(Base):
    def run_with(self, rid, segments, replies, duration=120.0):
        job = {'id': 1, 'kind': 'recording', 'result': json.dumps({'recording_id': rid})}
        with patch.object(recordings, 'transcribe', return_value=(segments, duration)) as tr, \
                patch.object(recordings.llm, 'chat', side_effect=replies) as chat, patch.object(recordings, 'CHUNK_WORDS', 10):
            recordings.run_job(job)
        return tr, chat

    def test_stamp_formats(self):
        self.assertEqual((recordings.stamp(65), recordings.stamp(3723), recordings.stamp(0)), ('1:05', '1:02:03', '0:00'))

    def test_chunks_split_on_segment_edges(self):
        segments = [seg(i * 5, 'w ' * 300) for i in range(10)]
        parts = recordings.chunks(segments, words=1000)
        self.assertEqual([len(p) for p in parts], [3, 3, 3, 1])
        self.assertEqual([s for p in parts for s in p], segments)
        self.assertEqual(recordings.chunks([], 1000), [])

    def test_meeting_run_saves_result_and_marks_done(self):
        rid = upload(kind='auto')
        final = json.dumps({'summary': 'We agreed the budget.', 'decisions': [{'text': 'Approve budget', 'at': '0:05'}],
                            'action_items': [{'text': 'Send the invoice', 'owner': 'Sam', 'at': '0:05'}]})
        _, chat = self.run_with(rid, [seg(0), seg(5)], ['{"kind":"meeting"}', '[0:00] opened', '[0:05] budget', final])
        row = recordings.get(rid)
        result = json.loads(row['result_json'])
        self.assertEqual((row['status'], row['progress'], result['kind']), ('done', 1, 'meeting'))
        self.assertEqual(result['action_items'][0], {'text': 'Send the invoice', 'owner': 'Sam', 'at': '0:05'})
        self.assertEqual(chat.call_count, 4)
        self.assertIn('recording.ready', [e['kind'] for e in events.recent(0, 50)])

    def test_silent_audio_fails_cleanly(self):
        rid = upload()
        _, chat = self.run_with(rid, [], [], duration=12.0)
        row = recordings.get(rid)
        self.assertEqual(row['status'], 'failed')
        self.assertIn('No speech found', row['error'])
        chat.assert_not_called()

    def test_bad_json_retries_once_then_falls_back(self):
        rid = upload(kind='lecture')
        _, chat = self.run_with(rid, [seg(0)], ['[0:00] intro', 'not json', 'still not json'])
        result = json.loads(recordings.get(rid)['result_json'])
        self.assertEqual(recordings.get(rid)['status'], 'done')
        self.assertTrue(result['partial'])
        self.assertEqual(result['summary'], 'still not json')
        self.assertEqual(chat.call_count, 3)

    def test_transcript_is_reused_after_an_interruption(self):
        rid = upload(kind='lecture')
        job = {'id': 1, 'kind': 'recording', 'result': json.dumps({'recording_id': rid})}
        with patch.object(recordings, 'transcribe', return_value=([seg(0)], 30.0)), \
                patch.object(recordings.llm, 'chat', side_effect=llm.BackgroundInterrupted()):
            with self.assertRaises(llm.BackgroundInterrupted):
                recordings.run_job(job)
        self.assertTrue(recordings.get(rid)['transcript_json'])
        final = json.dumps({'summary': 'S', 'outline': [{'title': 'Intro', 'points': ['a'], 'at': '0:00'}]})
        with patch.object(recordings, 'transcribe', side_effect=AssertionError('transcribed twice')), \
                patch.object(recordings.llm, 'chat', side_effect=['[0:00] intro', final]):
            recordings.run_job(job)
        self.assertEqual(recordings.get(rid)['status'], 'done')

    def test_missing_speech_recognition_fails_with_install_hint(self):
        rid = upload()
        job = {'id': 1, 'kind': 'recording', 'result': json.dumps({'recording_id': rid})}
        with patch.object(recordings.voice, 'stt_available', return_value=False):
            recordings.run_job(job)
        self.assertIn('faster-whisper', recordings.get(rid)['error'])
        self.assertEqual(recordings.get(rid)['status'], 'failed')

    def test_over_six_hours_is_refused(self):
        rid = upload()
        _, chat = self.run_with(rid, [seg(0)], [], duration=recordings.MAX_SECONDS + 1)
        self.assertEqual(recordings.get(rid)['status'], 'failed')
        self.assertIn('6 hours', recordings.get(rid)['error'])
        chat.assert_not_called()

    def test_job_runner_dispatches_recordings(self):
        rid = upload()
        job_id = db.rows("SELECT id FROM jobs WHERE kind='recording'")[0]['id']
        job = db.rows('SELECT * FROM jobs WHERE id=?', (job_id,))[0]

        def finish(_job):
            recordings.set_status(rid, 'done', 1)
        with patch.object(recordings, 'run_job', side_effect=finish) as run:
            jobs.run_job(job)
        run.assert_called_once()
        self.assertEqual(db.rows('SELECT status FROM jobs WHERE id=?', (job_id,))[0]['status'], 'completed')
        self.assertNotIn('job.completed', [e['kind'] for e in events.recent(0, 50)])


class Routes(Base):
    def setUp(self):
        super().setUp()
        self.servers = {}
        for name, handler in (('main', server.Handler), ('phone', voice.Handler)):
            httpd = ThreadingHTTPServer(('127.0.0.1', 0), handler)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            self.addCleanup(httpd.server_close)
            self.addCleanup(httpd.shutdown)
            self.servers[name] = httpd.server_address[1]
        for target in (patch.object(config, 'PASSWORD', ''), patch.object(config, 'PHONE_TOKEN', 'secret')):
            target.start()
            self.addCleanup(target.stop)

    def call(self, where, method, path, body=None, headers=None):
        request = urllib.request.Request(f'http://127.0.0.1:{self.servers[where]}{path}', data=body, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers, exc.read()

    def test_list_and_get_after_upload(self):
        status, _, raw = self.call('main', 'POST', '/api/recordings?name=a.mp3&title=Hi&kind=lecture', MP3)
        self.assertEqual(status, 200)
        rid = json.loads(raw)['id']
        listed = json.loads(self.call('main', 'GET', '/api/recordings')[2])['recordings']
        self.assertEqual([r['id'] for r in listed], [rid])
        item = json.loads(self.call('main', 'GET', f'/api/recordings/{rid}')[2])
        self.assertEqual((item['status'], item['title'], item['result']), ('uploaded', 'Hi', None))

    def test_range_request_returns_partial_content(self):
        rid = upload(b'ID3' + bytes(range(256)) * 4)
        status, headers, data = self.call('main', 'GET', f'/api/recordings/{rid}/audio', headers={'Range': 'bytes=100-199'})
        self.assertEqual((status, len(data), headers['Content-Range']), (206, 100, 'bytes 100-199/1027'))
        status, headers, data = self.call('main', 'GET', f'/api/recordings/{rid}/audio')
        self.assertEqual((status, len(data), headers['Accept-Ranges']), (200, 1027, 'bytes'))

    def test_plan_button_creates_a_task(self):
        rid = upload()
        result = {'kind': 'meeting', 'summary': 's', 'action_items': [{'text': 'Send the invoice', 'owner': '', 'at': '1:05'}]}
        db.execute("UPDATE recordings SET status='done',result_json=? WHERE id=?", (json.dumps(result), rid))
        status, _, raw = self.call('main', 'POST', f'/api/recordings/{rid}/plan', json.dumps({'index': 0}).encode(), {'Content-Type': 'application/json'})
        self.assertEqual(status, 200)
        self.assertEqual(planner.task_detail(json.loads(raw)['task_id'])['title'], 'Send the invoice')
        self.assertEqual(self.call('main', 'POST', f'/api/recordings/{rid}/plan', b'{"index": 5}', {'Content-Type': 'application/json'})[0], 400)

    def test_delete_route(self):
        rid = upload()
        self.assertEqual(self.call('main', 'POST', f'/api/recordings/{rid}/delete', b'{}', {'Content-Type': 'application/json'})[0], 200)
        self.assertIsNone(recordings.get(rid))
        self.assertEqual(self.call('main', 'POST', f'/api/recordings/{rid}/delete', b'{}', {'Content-Type': 'application/json'})[0], 400)

    def test_phone_upload_needs_the_token(self):
        path = '/api/voice/phone/recording?name=a.m4a'
        body = b'\0\0\0\x20ftypM4A ' + b'\0' * 100
        self.assertEqual(self.call('phone', 'POST', path, body)[0], 403)
        self.assertEqual(self.call('phone', 'POST', path, body, {'Authorization': 'Bearer wrong'})[0], 403)
        self.assertEqual(list(recordings.audio_dir().iterdir()), [])
        status, _, raw = self.call('phone', 'POST', path, body, {'Authorization': 'Bearer secret'})
        self.assertEqual(status, 200)
        self.assertTrue(recordings.get(json.loads(raw)['id']))
        with patch.object(config, 'PHONE_TOKEN', ''):
            self.assertEqual(self.call('phone', 'POST', path, body, {'Authorization': 'Bearer secret'})[0], 503)

    def test_cross_site_upload_refused(self):
        status, _, _ = self.call('main', 'POST', '/api/recordings?name=a.mp3', MP3, {'Origin': 'https://evil.example'})
        self.assertEqual(status, 403)
        self.assertEqual(db.rows('SELECT id FROM recordings'), [])


if __name__ == '__main__':
    unittest.main()
