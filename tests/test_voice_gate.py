import unittest
from unittest.mock import patch

import tempfile
from pathlib import Path

from sage import config, db, voice, voiceprint

PCM = bytes(32000)


class GateTests(unittest.TestCase):
    def detect(self, lang, prob):
        return patch.object(voice, 'detect_language', return_value=(lang, prob))

    def test_wake_requests_skip_every_gate(self):
        with self.detect('nl', 0.99), patch.object(config, 'VOICE_ALWAYS_ON', False):
            self.assertEqual(voice.gate('wake', PCM), 'ok')
            self.assertEqual(voice.gate('', PCM), 'ok')

    def test_vad_request_is_dropped_when_always_on_is_off(self):
        with self.detect('en', 0.99), patch.object(config, 'VOICE_ALWAYS_ON', False):
            self.assertEqual(voice.gate('vad', PCM), 'off')

    def test_vad_request_is_dropped_while_sage_is_speaking(self):
        with self.detect('en', 0.99), patch.object(voice, '_effective_ring', return_value='speaking'):
            self.assertEqual(voice.gate('vad', PCM), 'speaking')

    def test_dutch_and_unsure_audio_is_dropped(self):
        for lang, prob in (('nl', 0.9), ('en', 0.3), ('de', 0.95)):
            with self.detect(lang, prob):
                self.assertEqual(voice.gate('vad', PCM), 'language', (lang, prob))

    def test_english_passes(self):
        with self.detect('en', 0.9):
            self.assertEqual(voice.gate('vad', PCM), 'ok')

    def test_detection_failure_answers(self):
        with patch.object(voice, 'detect_language', side_effect=RuntimeError('no whisper')):
            self.assertEqual(voice.gate('vad', PCM), 'ok')

    def test_a_dropped_request_writes_no_text_to_the_audit_log(self):
        with patch.object(voice.db, 'execute') as write:
            voice.audit('ask', 'dropped_language', '10.0.0.5')
        self.assertEqual(write.call_args.args[1][4], '')       # the `heard` column


class VoiceCheckAndEnrolmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'test.db')
        p.start()
        self.addCleanup(p.stop)
        db.init()

    def test_vad_request_from_another_voice_is_dropped_and_my_voice_passes(self):
        with patch.object(voiceprint, 'embed', return_value=[1.0, 0.0]):
            voiceprint.enroll([PCM])
        with patch.object(voice, 'detect_language', return_value=('en', 0.9)):
            with patch.object(voiceprint, 'embed', return_value=[0.0, 1.0]):
                self.assertEqual(voice.gate('vad', PCM), 'voice')
            with patch.object(voiceprint, 'embed', return_value=[1.0, 0.0]):
                self.assertEqual(voice.gate('vad', PCM), 'ok')
                self.assertEqual(voice.gate('wake', PCM), 'ok')

    def test_enrolment_collects_five_samples_then_enrols(self):
        with patch.object(voiceprint, 'embed', return_value=[1.0, 0.0]):
            self.assertIn('5 sentences', voice._enrolment_step('Sage, learn my voice', PCM))
            self.assertTrue(voiceprint.enrolling())
            for n in range(1, 5):
                self.assertIn(f'Sample {n} of 5', voice._enrolment_step('this is a sentence', PCM))
            self.assertIn('Got it', voice._enrolment_step('another sentence', PCM))
        self.assertFalse(voiceprint.enrolling())
        self.assertTrue(voiceprint.enrolled())
        self.assertIsNone(voice._enrolment_step('what time is it', PCM))      # normal talk goes to the assistant again

    def test_enrolment_without_a_model_stops_cleanly(self):
        with patch.object(voiceprint, 'embed', side_effect=RuntimeError('no model')):
            voice._enrolment_step('learn my voice', PCM)
            for _ in range(5):
                reply = voice._enrolment_step('a sentence', PCM)
        self.assertIn('could not learn', reply)
        self.assertFalse(voiceprint.enrolling())

    def test_dutch_is_never_stored_as_an_enrolment_sample(self):
        with patch.object(voiceprint, 'embed', return_value=[1.0, 0.0]), patch.object(voice, 'detect_language', return_value=('nl', 0.9)):
            voiceprint.start_enrollment()
            self.assertEqual(voice.gate('vad', PCM), 'language')
            self.assertEqual(voiceprint.samples_left(), 5)


if __name__ == '__main__':
    unittest.main()
