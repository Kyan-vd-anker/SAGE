import unittest
from unittest.mock import patch

from sage import config, voice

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


if __name__ == '__main__':
    unittest.main()
