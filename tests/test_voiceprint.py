import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sage import config, voiceprint

PCM = bytes(32000)
ME, OTHER = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]


class VoiceprintTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(config, 'DATA', Path(self.tmp.name))
        p.start()
        self.addCleanup(p.stop)

    def voice(self, vector):
        return patch.object(voiceprint, 'embed', return_value=vector)

    def test_not_enrolled_always_matches(self):
        with self.voice(OTHER):
            self.assertFalse(voiceprint.enrolled())
            self.assertIsNone(voiceprint.score(PCM))
            self.assertTrue(voiceprint.matches(PCM))

    def test_enroll_then_same_voice_matches_other_voice_does_not(self):
        with self.voice(ME):
            voiceprint.enroll([PCM, PCM])
            self.assertTrue(voiceprint.enrolled())
            self.assertTrue(voiceprint.matches(PCM))
        with self.voice(OTHER):
            self.assertFalse(voiceprint.matches(PCM))

    def test_missing_model_fails_open(self):
        with self.voice(ME):
            voiceprint.enroll([PCM])
        with patch.object(voiceprint, 'embed', side_effect=RuntimeError('no model')):
            self.assertIsNone(voiceprint.score(PCM))
            self.assertTrue(voiceprint.matches(PCM))

    def test_enrolment_survives_a_restart(self):
        with self.voice(ME):
            voiceprint.enroll([PCM])
        self.assertTrue((Path(self.tmp.name) / 'voiceprint.json').exists())
        with self.voice(ME):
            self.assertAlmostEqual(voiceprint.score(PCM), 1.0)

    def test_threshold_is_configurable(self):
        with self.voice([1.0, 1.0, 0.0]):
            voiceprint.enroll([PCM])
        with self.voice(ME), patch.object(config, 'VOICEPRINT_MIN', 0.9):
            self.assertFalse(voiceprint.matches(PCM))
        with self.voice(ME), patch.object(config, 'VOICEPRINT_MIN', 0.5):
            self.assertTrue(voiceprint.matches(PCM))


if __name__ == '__main__':
    unittest.main()
