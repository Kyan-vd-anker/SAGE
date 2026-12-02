import time
import unittest
from unittest.mock import patch

from sage import ack, config, voice


def slow_converse(delay, stream=True, answer='Here is the answer. And more.', outcome='ok'):
    def fake(text, lang, who, origin='speaker', emit=None):
        time.sleep(delay)
        if stream and emit:
            emit({'type': 'plain'})
            for part in ('Here is the answer. ', 'And more.'):
                emit({'type': 'token', 'text': part})
        return answer, 'en', outcome, False
    return fake


class DefaultTests(unittest.TestCase):
    def test_off_by_default(self):
        self.assertFalse(config.SPECULATIVE_ACK)


class PickTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(config, 'SPECULATIVE_ACK', True)   # these test the wording, so switch the feature on
        p.start()
        self.addCleanup(p.stop)

    def test_wording_follows_the_lane(self):
        deep = ack.pick('walk me through the wiring for the wearable', 'en')
        self.assertIn(deep, ack._LINES['deep']['en'])
        reasoning = ack.pick('talk through the trade-offs of this design', 'en')
        self.assertIn(reasoning, ack._LINES['reasoning']['en'])
        self.assertIn(ack.pick('talk through the trade-offs of this design', 'nl'), ack._LINES['reasoning']['en'])      # always English now

    def test_short_requests_slash_commands_and_the_flag_get_nothing(self):
        self.assertIsNone(ack.pick('thanks', 'en'))
        self.assertIsNone(ack.pick('yes please', 'en'))
        self.assertIsNone(ack.pick('/tasks show me everything now', 'en'))
        with patch.object(config, 'SPECULATIVE_ACK', False):
            self.assertIsNone(ack.pick('walk me through the wiring for the wearable', 'en'))

    def test_same_request_gets_the_same_line(self):
        text = 'walk me through the wiring for the wearable'
        self.assertEqual(ack.pick(text, 'en'), ack.pick(text, 'en'))


class ConverseLiveAckTests(unittest.TestCase):
    ASK = 'walk me through the wiring for the wearable'

    def setUp(self):
        for p in (patch.object(ack, 'ACK_DELAY', 0.1), patch.object(config, 'SPECULATIVE_ACK', True),
                  patch.object(voice.vu, 'match_intent', return_value=None)):
            p.start()
            self.addCleanup(p.stop)

    def test_slow_streamed_reply_gets_an_ack_then_the_whole_reply(self):
        with patch.object(voice, 'converse', side_effect=slow_converse(0.5)):
            spoken, lang, outcome, listen, live = voice.converse_live(self.ASK, 'en', 'ip')
            self.assertIn(spoken, ack._LINES['deep']['en'])
            self.assertFalse(listen)
            self.assertIsNotNone(live)
            self.assertEqual(list(live.remaining()), ['Here is the answer.', 'And more.'])

    def test_unstreamed_reply_is_spoken_after_the_ack(self):
        with patch.object(voice, 'converse', side_effect=slow_converse(0.4, stream=False, answer='Timer set for ten minutes.')):
            spoken, _, _, _, live = voice.converse_live(self.ASK, 'en', 'ip')
            self.assertIn(spoken, ack._LINES['deep']['en'])
            self.assertEqual(list(live.remaining()), ['Timer set for ten minutes.'])

    def test_held_approval_is_still_spoken(self):
        with patch.object(voice, 'converse', side_effect=slow_converse(0.4, stream=False, answer='I need your approval.', outcome='held')):
            _, _, _, _, live = voice.converse_live(self.ASK, 'en', 'ip')
            self.assertEqual(list(live.remaining()), ['I need your approval.'])

    def test_quick_reply_has_no_ack(self):
        with patch.object(ack, 'ACK_DELAY', 2.0), patch.object(voice, 'converse', side_effect=slow_converse(0.0, stream=False, answer='Sure thing.')):
            spoken, _, outcome, _, live = voice.converse_live(self.ASK, 'en', 'ip')
        self.assertEqual((spoken, outcome, live), ('Sure thing.', 'ok', None))

    def test_quick_streamed_reply_is_returned_whole_as_before(self):
        with patch.object(ack, 'ACK_DELAY', 2.0), patch.object(voice, 'converse', side_effect=slow_converse(0.0)):
            spoken, _, _, _, live = voice.converse_live(self.ASK, 'en', 'ip')
        self.assertEqual((spoken, live), ('Here is the answer. And more.', None))

    def test_no_ack_when_off_or_for_a_status_intent(self):
        with patch.object(voice, 'converse', side_effect=slow_converse(0.4, stream=False, answer='All quiet.')):
            with patch.object(config, 'SPECULATIVE_ACK', False):
                self.assertEqual(voice.converse_live(self.ASK, 'en', 'ip')[0], 'All quiet.')
            with patch.object(voice.vu, 'match_intent', return_value='status'):
                self.assertEqual(voice.converse_live(self.ASK, 'en', 'ip')[0], 'All quiet.')


if __name__ == '__main__':
    unittest.main()
