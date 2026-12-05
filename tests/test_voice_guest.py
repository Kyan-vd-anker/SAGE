import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sage import config, db, eyes, memory, voice, voiceprint

PCM = bytes(32000)


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'test.db', VOICEPRINT_MIN=0.55, VOICEPRINT_BORDER=0.40)
        p.start()
        self.addCleanup(p.stop)
        db.init()

    def access(self, score, seen, enrolled=True, face=False, trigger='vad'):
        with patch.object(voice, 'detect_language', return_value=('en', 0.9)), patch.object(voiceprint, 'enrolling', return_value=False), \
                patch.object(voiceprint, 'enrolled', return_value=enrolled), patch.object(voiceprint, 'score', return_value=score), \
                patch.object(eyes, 'presence', return_value=seen), patch.object(eyes, 'face_enrolled', return_value=face):
            return voice.gate(trigger, PCM)

    def test_matching_voice_is_the_owner_for_both_triggers(self):
        for trigger in ('vad', 'wake'):
            self.assertEqual(self.access(0.8, 'owner', trigger=trigger), 'ok')
            self.assertEqual(self.access(0.8, 'other', trigger=trigger), 'ok')      # Kyan with a visitor in the room is still Kyan

    def test_another_voice_is_a_guest_when_the_camera_watches_even_by_wake_word(self):
        for trigger in ('vad', 'wake'):
            for seen in ('owner', 'other', 'nobody'):
                self.assertEqual(self.access(0.1, seen, trigger=trigger), 'guest', (trigger, seen))

    def test_camera_off_keeps_todays_behaviour(self):
        self.assertEqual(self.access(0.1, 'unknown', trigger='vad'), 'voice')      # dropped, as before
        self.assertEqual(self.access(0.1, 'unknown', trigger='wake'), 'ok')       # wake-word requests were never checked

    def test_borderline_voice_counts_only_with_the_owners_face_alone(self):
        self.assertEqual(self.access(0.48, 'owner'), 'ok')
        self.assertEqual(self.access(0.48, 'other'), 'guest')
        self.assertEqual(self.access(0.48, 'nobody'), 'guest')
        self.assertEqual(self.access(0.30, 'owner'), 'guest')      # below the border no face rescues it

    def test_a_voice_check_that_cannot_run_falls_back_to_the_face(self):
        self.assertEqual(self.access(None, 'nobody', enrolled=True), 'ok')      # as before: an unverifiable voice is let through
        self.assertEqual(self.access(None, 'other', enrolled=True, face=True), 'guest')

    def test_without_a_voiceprint_the_face_decides(self):
        self.assertEqual(self.access(None, 'other', enrolled=False, face=True), 'guest')
        self.assertEqual(self.access(None, 'owner', enrolled=False, face=True), 'ok')
        self.assertEqual(self.access(None, 'nobody', enrolled=False, face=True), 'ok')
        self.assertEqual(self.access(None, 'other', enrolled=False, face=False), 'ok')      # nothing enrolled: as before


class GuestReplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'test.db')
        p.start()
        self.addCleanup(p.stop)
        db.init()
        voice._guest_said['at'] = 0.0

    def handler(self):
        sent = []
        handler = SimpleNamespace(headers={}, _send=lambda status: status, _json=lambda data, status=200: status,
                                  _stream_speech=lambda text, lang, headers, ring, live=None: sent.append(text) or 'spoken')
        handler._guest = lambda text, ip: voice.Handler._guest(handler, text, ip)
        return handler, sent

    def ask(self, handler):
        with patch.object(voice.vu, 'parse_audio', return_value=b'pcm'), patch.object(voice.vu, 'seconds', return_value=1), \
                patch.object(voice.vu, 'rms', return_value=100), patch.object(voice, 'transcribe', return_value=('Sage, show me his projects', 'en')), \
                patch.object(voice.vu, 'looks_like_noise', return_value=False), patch.object(voice, 'gate', return_value='guest'), \
                patch.object(voice, '_bump'), patch.object(voice, 'audit'):
            return voice.Handler._ask(handler, b'audio', 'speaker-ip')

    def test_a_guest_never_reaches_the_agent_and_the_prompt_holds_none_of_kyans_data(self):
        memory.save('Kyan is building the Rocket Motor', kind='fact', source='test')
        db.execute("INSERT INTO projects(name,created_at) VALUES('Secret Rocket Motor',?)", (db.now(),))
        handler, sent = self.handler()
        with patch('sage.agent.respond', side_effect=AssertionError('guest reached the agent')), \
                patch.object(voice, 'converse', side_effect=AssertionError('guest reached converse')), \
                patch('sage.llm.chat', return_value='Sorry, I can not share that.') as chat:
            self.assertEqual(self.ask(handler), 'spoken')
        sent_prompt = ' '.join(str(m['content']) for m in chat.call_args[0][0])
        self.assertNotIn('Rocket', sent_prompt)
        self.assertNotIn('tools', chat.call_args.kwargs)
        self.assertTrue(sent[0].startswith("You're not Kyan"))
        self.assertEqual(len(db.rows("SELECT id FROM memories WHERE content LIKE '%Show me his%'")), 0)      # a guest's words are never stored

    def test_the_not_kyan_line_is_spoken_at_most_once_a_minute(self):
        handler, sent = self.handler()
        with patch('sage.llm.chat', return_value='Fine.'):
            self.ask(handler)
            self.ask(handler)
        self.assertTrue(sent[0].startswith("You're not Kyan"))
        self.assertFalse(sent[1].startswith("You're not Kyan"))

    def test_a_model_failure_gives_a_polite_refusal(self):
        with patch('sage.llm.chat', side_effect=RuntimeError('down')):
            self.assertIn("can't help", voice.guest_reply('hello'))


if __name__ == '__main__':
    unittest.main()


class BlindCameraWakeWordTests(unittest.TestCase):
    def test_wake_word_with_camera_on_but_blind_and_wrong_voice_is_guest(self):
        from unittest import mock
        from sage import voice, eyes, voiceprint, config
        with mock.patch.object(config, 'EYES', True), mock.patch.object(eyes, 'presence', return_value='unknown'), \
             mock.patch.object(voiceprint, 'enrolled', return_value=True), mock.patch.object(voiceprint, 'enrolling', return_value=False), \
             mock.patch.object(voiceprint, 'score', return_value=0.1):
            self.assertEqual(voice.gate('wake', b'\0' * 100), 'guest')
