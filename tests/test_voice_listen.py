import unittest

from sage import voice


class ListenAfterQuestionTests(unittest.TestCase):
    def setUp(self):
        voice._ann.clear()
        self.addCleanup(voice._ann.clear)

    def listen_of(self, text, **kw):
        voice.announce(text, **kw)
        return voice._ann[-1]['listen']

    def test_a_question_opens_the_mic_by_itself(self):
        self.assertTrue(self.listen_of('You made five commits. Want me to write tests?'))
        self.assertTrue(self.listen_of('Zal ik het model maken?'))

    def test_a_statement_does_not(self):
        self.assertFalse(self.listen_of('Your brief is ready.'))
        self.assertFalse(self.listen_of('Is it done? Yes, it is done.'))

    def test_an_explicit_listen_is_kept(self):
        self.assertTrue(self.listen_of('Timer done.', listen=True))

    def test_converse_judges_questions_the_same_way(self):
        self.assertTrue(voice.asks_question('Which one do you want?)'))
        self.assertFalse(voice.asks_question(''))


    def test_a_streamed_reply_that_ends_in_a_question_queues_a_silent_listen(self):
        self.assertEqual(voice.listen_after('That is done.'), 0)
        self.assertEqual(voice._ann, [])
        self.assertTrue(voice.listen_after('Which one do you want?'))
        item = voice._ann[-1]
        self.assertEqual((item['listen'], item['silent'], item['text']), (True, True, ''))


    def test_the_silent_listen_is_only_given_to_the_speaker_that_asks_for_it(self):
        voice.listen_after('Which one?')
        voice.announce('Timer done.')
        self.assertEqual(voice.next_announcement(0)['text'], 'Timer done.')
        self.assertIsNone(voice.next_announcement(0))            # a normal poll never gets the silent item
        self.assertTrue(voice.next_announcement(0, silent=True)['silent'])


if __name__ == '__main__':
    unittest.main()
