import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sage import config, db, eyes


def feed(tracker, start, seconds, faces, motion, step=0.5):
    events, t = [], start
    while t < start + seconds:
        events += tracker.update(t, faces, motion)
        t += step
    return events, t


class TrackerTests(unittest.TestCase):
    def test_presence_is_debounced(self):
        t = eyes.Tracker()
        t.update(0, ['owner'], 0)
        t.update(1, ['owner'], 0)
        self.assertEqual(t.presence, 'nobody')
        t.update(2, ['owner'], 0)
        self.assertEqual(t.presence, 'owner')

    def test_other_face_wins_over_owner(self):
        t = eyes.Tracker()
        feed(t, 0, 3, ['owner', 'other'], 0)
        self.assertEqual(t.presence, 'other')

    def test_active_then_paused_then_ended(self):
        t = eyes.Tracker()
        events, now = feed(t, 0, 30, ['owner'], 0.3)
        self.assertEqual(events, ['activity_started'])
        self.assertEqual(t.activity, 'active')
        more, now = feed(t, now, 15, ['owner'], 0.0)
        self.assertEqual(more, ['paused'])
        more, now = feed(t, now, 130, ['owner'], 0.0)
        self.assertEqual(more, ['ended'])
        self.assertEqual(t.activity, 'present')

    def test_brief_motion_is_not_activity(self):
        t = eyes.Tracker()
        events, now = feed(t, 0, 5, ['owner'], 0.3)
        more, _ = feed(t, now, 60, ['owner'], 0.0)
        self.assertEqual(events + more, [])
        self.assertEqual(t.activity, 'present')

    def test_motion_without_anyone_there_is_not_activity(self):
        t = eyes.Tracker()
        events, _ = feed(t, 0, 60, [], 0.4)
        self.assertEqual(events, [])
        self.assertEqual(t.activity, 'away')

    def test_leaving_ends_the_activity(self):
        t = eyes.Tracker()
        _, now = feed(t, 0, 30, ['owner'], 0.3)
        events, _ = feed(t, now, 140, [], 0.0)
        self.assertIn('ended', events)
        self.assertEqual(t.activity, 'away')

    def test_resuming_after_a_pause_needs_sustained_motion(self):
        t = eyes.Tracker()
        _, now = feed(t, 0, 30, ['owner'], 0.3)
        _, now = feed(t, now, 15, ['owner'], 0.0)
        self.assertEqual(t.activity, 'paused')
        _, now = feed(t, now, 5, ['owner'], 0.3)
        self.assertEqual(t.activity, 'paused')
        _, now = feed(t, now, 25, ['owner'], 0.3)
        self.assertEqual(t.activity, 'active')


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        p = patch.multiple(config, DATA=root, DB_PATH=root / 'sage.db', EYES_LOOKS_PER_HOUR=6)
        p.start()
        self.addCleanup(p.stop)
        db.init()


class QuietTests(Base):
    def test_quiet_is_saved_and_expires(self):
        self.assertFalse(eyes.is_quiet(100))
        until = eyes.be_quiet(60, now=100)
        self.assertEqual(until, 100 + 3600)
        self.assertTrue(eyes.is_quiet(3699))
        self.assertFalse(eyes.is_quiet(3701))
        eyes.end_quiet()
        self.assertFalse(eyes.is_quiet(101))

    def test_a_zero_or_negative_request_still_means_at_least_a_minute(self):
        self.assertEqual(eyes.be_quiet(0, now=0), 60)


class LookTests(Base):
    def test_blocked_when_quiet_or_busy(self):
        looks = eyes.Looks()
        self.assertTrue(looks.may_look(1000, 'start', idle=True))
        self.assertFalse(looks.may_look(1000, 'start', idle=False))
        eyes.be_quiet(60, now=1000)
        self.assertFalse(looks.may_look(1000, 'start', idle=True))

    def test_hourly_cap_and_pause_spacing(self):
        looks = eyes.Looks()
        for i in range(6):
            looks.record_look(1000 + i, 'start')
        self.assertFalse(looks.may_look(1100, 'start', idle=True))
        self.assertTrue(looks.may_look(1000 + 3700, 'start', idle=True))
        other = eyes.Looks()
        other.record_look(1000, 'pause')
        self.assertFalse(other.may_look(1300, 'pause', idle=True))
        self.assertTrue(other.may_look(1700, 'pause', idle=True))

    def test_parse_look_accepts_prose_fences_and_thinking(self):
        good = '{"label":"soldering","issue":"bridge between pins","idea":"","question":"","confidence":0.8}'
        for raw in (good, '```json\n' + good + '\n```', '<think>hm</think>Sure: ' + good + ' done'):
            self.assertEqual(eyes.parse_look(raw)['issue'], 'bridge between pins')

    def test_parse_look_rejects_junk_and_low_confidence(self):
        self.assertIsNone(eyes.parse_look('no json here'))
        self.assertIsNone(eyes.parse_look('[1,2]'))
        self.assertIsNone(eyes.parse_look('{"label":"x","confidence":0.3}'))
        self.assertIsNone(eyes.parse_look('{"label":"x","confidence":"high"}'))


class CaptureTests(Base):
    def setUp(self):
        super().setUp()
        import numpy as np
        self.np = np
        eyes._state.update(camera='off', frame=None, frame_at=0.0, prev=None, log='')
        eyes._tracker = eyes.Tracker()
        self.owner = np.array([1.0, 0.0, 0.0])
        self.stranger = np.array([0.0, 1.0, 0.0])

    def frames(self, n):
        return [self.np.zeros((4, 4, 3), dtype='uint8') for _ in range(n)]

    def test_motion_energy(self):
        a = self.np.zeros((10, 10, 3), dtype='uint8')
        b = a.copy()
        b[:5] = 200
        self.assertEqual(eyes.motion_energy(a, a), 0.0)
        self.assertAlmostEqual(eyes.motion_energy(a, b), 0.5)
        self.assertEqual(eyes.motion_energy(None, a), 0.0)
        self.assertEqual(eyes.motion_energy(a, self.np.zeros((5, 5, 3), dtype='uint8')), 0.0)

    def test_enrol_then_classify_owner_and_stranger(self):
        with patch.object(eyes, 'features', return_value=[self.owner]):
            self.assertEqual(eyes.enroll_face(self.frames(4)), 4)
        self.assertTrue(eyes.face_enrolled())
        with patch.object(eyes, 'features', return_value=[self.owner, self.stranger]):
            self.assertEqual(eyes.classify(self.frames(1)[0]), ['owner', 'other'])
        eyes.forget_face()
        self.assertFalse(eyes.face_enrolled())
        with patch.object(eyes, 'features', return_value=[self.owner]):
            self.assertEqual(eyes.classify(self.frames(1)[0]), ['other'])      # nobody is the owner until a face is enrolled

    def test_enrol_refuses_zero_or_two_faces(self):
        for found in ([], [self.owner, self.stranger]):
            with patch.object(eyes, 'features', return_value=found):
                with self.assertRaises(ValueError):
                    eyes.enroll_face(self.frames(5))
        self.assertFalse(eyes.face_enrolled())

    def test_loop_without_a_camera_reports_it_and_never_raises(self):
        calls = []

        def no_camera():
            calls.append(1)
            eyes._stop.set()
            return None
        eyes._stop.clear()
        with patch.object(config, 'EYES', True):
            eyes.run(open_camera=no_camera, retry=0)
        self.assertEqual(calls, [1])
        self.assertEqual(eyes.status()['camera'], 'off')
        self.assertEqual(eyes.presence(), 'unknown')

    def test_loop_processes_frames_and_stores_nothing_on_disk(self):
        class Fake:
            def __init__(self, frames):
                self.frames = list(frames)

            def read(self):
                if not self.frames:
                    eyes._stop.set()
                    return False, None
                return True, self.frames.pop(0)

            def release(self):
                pass
        eyes._stop.clear()
        before = {p for p in Path(self.tmp.name).rglob('*') if p.is_file()}
        with patch.object(eyes, 'classify', return_value=['owner']), patch.object(eyes, '_resize', side_effect=lambda f: f):
            eyes.run(open_camera=lambda: Fake(self.frames(5)), interval=0, retry=0)
        self.assertEqual(eyes._tracker.presence, 'owner')
        self.assertEqual({p for p in Path(self.tmp.name).rglob('*') if p.is_file()} - before, set())

    def test_a_face_model_failure_does_not_stop_the_loop(self):
        with patch.object(eyes, 'classify', side_effect=RuntimeError('onnx broke')):
            self.assertEqual(eyes.process(self.frames(1)[0], 1.0), [])
        self.assertIn('face check failed', eyes._state['log'])


class LookFlowTests(Base):
    GOOD = '{"label":"soldering","issue":"two pins look bridged","idea":"","question":"","confidence":0.9}'

    def setUp(self):
        super().setUp()
        eyes._looks = eyes.Looks()
        eyes._act.update(label='', started=0.0, asked=False, last_comment=0.0, notes=[])
        p = patch.object(eyes, 'presence', return_value='owner')
        p.start()
        self.addCleanup(p.stop)
        self.sync()

    def sync(self):
        """Run looks inline instead of on a thread so the tests can assert."""
        def inline(kind, now):
            if not eyes._looks.may_look(now, kind, idle=True) or not eyes._look_busy.acquire(False):
                return False
            eyes._looks.record_look(now, kind)
            eyes._do_look(kind, now)
            return True
        p = patch.object(eyes, '_look_async', inline)
        p.start()
        self.addCleanup(p.stop)

    def test_start_looks_once_and_labels_the_activity(self):
        with patch.object(eyes, '_ask_model', return_value=self.GOOD) as model, patch.object(eyes, 'deliver') as deliver:
            eyes.on_events(['activity_started'], 1000)
        self.assertEqual(model.call_count, 1)
        self.assertEqual(eyes._act['label'], 'soldering')
        deliver.assert_not_called()      # the first look only labels

    def test_pause_comment_is_delivered_once_then_suppressed(self):
        eyes._act['label'] = 'soldering'
        with patch.object(eyes, '_ask_model', return_value=self.GOOD), patch.object(eyes, 'deliver') as deliver:
            eyes.on_events(['paused'], 1000)
            eyes.on_events(['paused'], 1000 + 200)      # inside both the look spacing and the comment spacing
        deliver.assert_called_once_with('two pins look bridged')

    def test_quiet_means_no_look_and_no_comment(self):
        eyes.be_quiet(60, now=1000)
        with patch.object(eyes, '_ask_model', return_value=self.GOOD) as model, patch.object(eyes, 'deliver') as deliver:
            eyes.on_events(['activity_started', 'paused'], 1000)
        model.assert_not_called()
        deliver.assert_not_called()

    def test_at_most_one_question_per_activity(self):
        ask = '{"label":"assembling","issue":"","idea":"","question":"What are you building?","confidence":0.9}'
        eyes._act['label'] = 'assembling'
        with patch.object(eyes, '_ask_model', return_value=ask), patch.object(eyes, 'deliver') as deliver:
            eyes.on_events(['paused'], 1000)
            eyes.on_events(['paused'], 1000 + 1000)
        deliver.assert_called_once_with('What are you building?')

    def test_a_failing_model_is_not_retried_in_a_loop(self):
        eyes._act['label'] = 'soldering'
        with patch.object(eyes, '_ask_model', side_effect=RuntimeError('timeout')) as model, patch.object(eyes, 'deliver'):
            eyes.on_events(['paused'], 1000)
            eyes.on_events(['paused'], 1010)
        self.assertEqual(model.call_count, 1)
        self.assertIn('look failed', eyes._state['log'])

    def test_ended_stores_one_text_note_and_no_image(self):
        eyes._act.update(label='soldering', started=0.0, notes=['two pins look bridged'])
        with patch('sage.memory.save') as save:
            eyes.on_events(['ended'], 1800)
        save.assert_called_once()
        text = save.call_args[0][0]
        self.assertIn('soldering', text)
        self.assertIn('30 minutes', text)
        self.assertEqual(save.call_args.kwargs['kind'], 'observation')
        self.assertEqual(eyes._act['label'], '')

    def test_delivery_goes_to_the_speaker_only_when_alone_with_the_owner(self):
        with patch('sage.voice.announce') as announce, patch('sage.telegram.notify_text') as text:
            eyes.deliver('hello')
            announce.assert_called_once_with('hello')
            with patch.object(eyes, 'presence', return_value='other'):
                eyes.deliver('private remark')
            text.assert_called_once_with('private remark')
            self.assertEqual(announce.call_count, 1)

    def test_a_direct_question_ignores_quiet_and_the_caps(self):
        eyes.be_quiet(60, now=0)
        with patch.object(eyes, '_ask_model', return_value='A soldering iron and a board.') as model:
            self.assertIn('soldering iron', eyes.look_now('what do you see'))
        self.assertEqual(model.call_args[0][1], eyes.DIRECT_SYSTEM)
        with patch.object(eyes, '_ask_model', return_value=None):
            self.assertIn("can't see", eyes.look_now('x'))


class ModuleTests(Base):
    def setUp(self):
        super().setUp()
        import importlib.util
        spec = importlib.util.spec_from_file_location('eyes_module', Path(__file__).resolve().parent.parent / 'sage' / 'addons' / 'eyes' / 'module.py')
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)

    def test_learning_means_at_least_an_hour(self):
        with patch.object(eyes, 'be_quiet', return_value=0) as quiet:
            self.mod._quiet({'minutes': 10, 'learning': True})
            self.mod._quiet({'minutes': 10})
            self.mod._quiet({})
        self.assertEqual([c.args[0] for c in quiet.call_args_list], [60, 10, 60])

    def test_quiet_then_end_quiet(self):
        self.assertIn('quiet', self.mod._quiet({'learning': True}))
        self.assertTrue(eyes.is_quiet())
        self.mod._end_quiet({})
        self.assertFalse(eyes.is_quiet())

    def test_learn_face_needs_the_camera_and_reports_a_clear_failure(self):
        with patch.object(config, 'EYES', False):
            self.assertIn('camera is off', self.mod._learn_face({}))
        with patch.object(config, 'EYES', True), patch.object(self.mod.time, 'sleep'), \
                patch.object(eyes, 'enroll_face', side_effect=ValueError('I need to see exactly one face')):
            self.assertIn('could not learn', self.mod._learn_face({}))

    def test_status_route_and_every_tool_is_registered_without_image_data(self):
        from unittest.mock import MagicMock
        api = MagicMock()
        names = []
        api.tool.side_effect = lambda name, *a, **k: names.append(name)
        self.mod.register(api)
        self.assertEqual(set(names), {'be_quiet', 'end_quiet', 'learn_my_face', 'forget_my_face', 'eyes_off', 'eyes_on', 'what_do_you_see'})
        status = self.mod._status_route(lambda k, d='': d)
        self.assertNotIn('frame', status)
        self.assertEqual(status['presence'], 'unknown')

    def test_forget_my_face(self):
        eyes._set_setting('eyes_face', '[1, 2]')
        self.mod._forget_face({})
        self.assertFalse(eyes.face_enrolled())


if __name__ == '__main__':
    unittest.main()


class ReviewFixTests(unittest.TestCase):
    def test_second_face_seen_once_blocks_owner_presence(self):
        t = eyes.Tracker()
        for i in range(3):
            t.update(i, ['owner'], 0)
        self.assertEqual(t.presence, 'owner')
        t.update(4, ['owner', 'other'], 0)
        self.assertEqual(t.presence, 'other')

    def test_offline_models_are_not_retried_every_frame(self):
        import numpy as np
        from unittest import mock
        eyes._models.clear(); eyes._models_retry[0] = 0.0
        with mock.patch.dict('sys.modules', {'cv2': mock.MagicMock()}), mock.patch.object(eyes, 'ensure_models', return_value=False) as m:
            eyes.features(np.zeros((8, 8, 3), np.uint8)); eyes.features(np.zeros((8, 8, 3), np.uint8))
        self.assertEqual(m.call_count, 1)
        eyes._models_retry[0] = 0.0
