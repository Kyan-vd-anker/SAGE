import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'homelab' / 'planner'))
import ics  # noqa: E402
import plan  # noqa: E402
import planner  # noqa: E402

FROM, TO = datetime(2027, 1, 1), datetime(2027, 2, 1)
WEEKLY = ('UID:a\nSUMMARY:Statistics lecture\nDTSTART:20270104T090000\nDTEND:20270104T110000\n'
          'RRULE:FREQ=WEEKLY;COUNT=3')


def calendar(*events):
    return 'BEGIN:VCALENDAR\n' + ''.join(f'BEGIN:VEVENT\n{e}\nEND:VEVENT\n' for e in events) + 'END:VCALENDAR\n'


def starts(text):
    return [event['start'] for event in ics.parse(text, FROM, TO)]


class Calendar(unittest.TestCase):
    def test_weekly_lecture_with_exception_date(self):
        self.assertEqual(starts(calendar(WEEKLY + '\nEXDATE:20270111T090000')),
                         [datetime(2027, 1, 4, 9), datetime(2027, 1, 18, 9)])

    def test_moved_instance_replaces_original(self):
        moved = ('UID:a\nSUMMARY:Statistics lecture\nRECURRENCE-ID:20270111T090000\n'
                 'DTSTART:20270112T130000\nDTEND:20270112T150000')
        self.assertEqual(starts(calendar(WEEKLY, moved)),
                         [datetime(2027, 1, 4, 9), datetime(2027, 1, 12, 13), datetime(2027, 1, 18, 9)])

    def test_cancelled_instance_removes_original(self):
        gone = ('UID:a\nSUMMARY:x\nSTATUS:CANCELLED\nRECURRENCE-ID:20270111T090000\n'
                'DTSTART:20270111T090000\nDTEND:20270111T110000')
        self.assertEqual(starts(calendar(WEEKLY, gone)), [datetime(2027, 1, 4, 9), datetime(2027, 1, 18, 9)])

    def test_ignored_entries(self):
        self.assertEqual(starts(calendar(
            'DTSTART;VALUE=DATE:20270104\nDTEND;VALUE=DATE:20270105',
            'DTSTART:20270104T090000\nDTEND:20270104T100000\nSTATUS:CANCELLED',
            'DTSTART:20270104T090000\nDTEND:20270104T100000\nTRANSP:TRANSPARENT')), [])

    def test_folded_and_escaped_title(self):
        event = 'SUMMARY:Linear\n  algebra\\, hall 3\nDTSTART:20270104T090000\nDTEND:20270104T100000'
        self.assertEqual(ics.parse(calendar(event), FROM, TO)[0]['title'], 'Linear algebra, hall 3')

    def test_fetch_refuses_unsafe_links(self):
        for url in ('http://example.com/a.ics', 'https://127.0.0.1/a.ics', 'https://user:pw@example.com/a.ics'):
            with self.assertRaises(ValueError):
                ics.fetch(url)


NOW = datetime(2027, 1, 4, 9, 0)        # a Monday
WORKDAYS = {str(day): [['09:00', '18:00']] for day in range(5)}


def subject(**changes):
    return {'id': 'st', 'name': 'Statistics', 'match': '', 'difficulty': 3, 'exam': '2027-06-01',
            'start': '2027-01-04', 'sheets': 10, 'exams': 0, 'sheets_done': 0, 'exams_done': 0, **changes}


def config(**changes):
    return {'week_hours': 20, 'windows': WORKDAYS, 'busy': [], 'ics_url': '', 'subjects': [subject()],
            'activities': [], **changes}


def record(key, at, result, minutes=90, score=None):
    return {'key': key, 'at': at, 'result': result, 'minutes': minutes, 'score': score}


def minutes(blocks):
    return sum((b['end'] - b['start']).total_seconds() / 60 for b in blocks if b['kind'] != 'activity')


def at(day, hour, minute=0):
    return datetime(2027, 1, day, hour, minute)


class Sheets(unittest.TestCase):
    def test_first_block(self):
        block = plan.build(config(), [], [], NOW)['blocks'][0]
        self.assertEqual((block['key'], block['title'], block['start'], block['end']),
                         ('st:sheet:1', 'Statistics: sheet 1, without notes', at(4, 9), at(4, 10, 30)))

    def test_lecture_is_busy_and_opens_the_sheet(self):
        lectures = [{'start': at(4, 9), 'end': at(4, 11), 'title': 'STATISTICS lecture'}]
        self.assertEqual(plan.build(config(), [], lectures, NOW)['blocks'][0]['start'], at(4, 11))

    def test_only_80_percent(self):
        many = config(week_hours=10, subjects=[subject(sheets=20, start='2026-08-01')])
        self.assertEqual(minutes(plan.build(many, [], [], NOW)['blocks']), 480)

    def test_recorded_time_counts(self):
        many = config(week_hours=10, subjects=[subject(sheets=20, start='2026-08-01')])
        done = [record(f'st:sheet:{n}', '2027-01-04T08:00', 'got', 84) for n in range(1, 6)]
        self.assertEqual(minutes(plan.build(many, done, [], NOW)['blocks']), 60)

    def test_urgent_subject_first_and_no_three_in_a_row(self):
        two = config(subjects=[subject(start='2026-08-01', difficulty=5, exam='2027-01-20'),
                               subject(id='al', name='Algebra', start='2026-08-01', difficulty=1)])
        refs = [b['ref'] for b in plan.build(two, [], [], NOW)['blocks']]
        self.assertEqual(refs[:3], ['st', 'st', 'al'])

    def test_skip_is_not_replaced_today(self):
        open_sheets = config(subjects=[subject(start='2026-08-01')])
        skipped = [record('st:sheet:1', '2027-01-04T09:00', 'skip', 0)]
        today = [b for b in plan.build(open_sheets, skipped, [], NOW)['blocks'] if b['start'].day == 4]
        self.assertNotIn('st:sheet:1', [b['key'] for b in today])
        later = [b['key'] for b in plan.build(open_sheets, skipped, [], at(5, 9))['blocks']]
        self.assertEqual(later[0], 'st:sheet:1')

    def test_unfinished_returns_with_the_rest(self):
        half = [record('st:sheet:1', '2027-01-04T09:00', 'unfinished', 40)]
        block = plan.build(config(), half, [], NOW)['blocks'][0]
        self.assertEqual((block['key'], minutes([block])), ('st:sheet:1', 50))
        self.assertEqual(block['start'], at(4, 9, 15))

    def test_current_block_stays(self):
        current = plan.build(config(), [], [], NOW)['blocks'][0]
        blocks = plan.build(config(), [], [], at(4, 9, 40), current)['blocks']
        self.assertEqual(blocks[0], current)
        self.assertNotIn('st:sheet:1', [b['key'] for b in blocks[1:]])

    def test_same_inputs_same_plan(self):
        self.assertEqual(plan.build(config(), [], [], NOW), plan.build(config(), [], [], NOW))

    def test_empty_config(self):
        empty = config(windows={}, subjects=[])
        self.assertEqual(plan.build(empty, [], [], NOW), {'blocks': [], 'short': {}, 'progress': {}})

    def test_past_exam_and_overdone_counts(self):
        for change in ({'exam': '2027-01-04'}, {'exam': '2026-01-01'}, {'sheets_done': 12}):
            self.assertEqual(plan.build(config(subjects=[subject(**change)]), [], [], NOW)['blocks'], [])


def activity(**changes):
    return {'id': 'ru', 'name': 'Running', 'per_week': 1, 'minutes': 60, 'days': [2], 'at': None, **changes}


def done_sheets(result, numbers=(1,), day='2027-01-04'):
    return [record(f'st:sheet:{n}', f'{day}T12:00', result) for n in numbers]


class Later(unittest.TestCase):
    def one(self, **changes):
        return config(subjects=[subject(sheets=1, **changes)])

    def first(self, conf, history, day):
        blocks = plan.build(conf, history, [], datetime(2027, 1, day, 9))['blocks']
        return next((b for b in blocks if b['start'].day == day), None)     # today only

    def test_redo_dates(self):
        for result, day in (('couldnt', 7), ('struggled', 11), ('got', 25)):
            history = done_sheets(result)
            self.assertIsNone(self.first(self.one(), history, day - 1), result)
            block = self.first(self.one(), history, day)
            self.assertEqual((block['kind'], block['key'], minutes([block])), ('redo', 'st:sheet:1', 45), result)

    def test_redo_never_after_exam(self):
        block = self.first(self.one(exam='2027-01-12'), done_sheets('got'), 11)
        self.assertEqual(block['kind'], 'redo')

    def test_redo_done_does_not_repeat_at_once(self):
        history = done_sheets('couldnt') + done_sheets('got', day='2027-01-07')
        self.assertIsNone(self.first(self.one(), history, 8))

    def test_past_exam_only_in_last_three_weeks(self):
        conf = config(subjects=[subject(sheets=0, exams=2, exam='2027-02-01')])
        self.assertEqual(plan.build(conf, [], [], NOW)['blocks'], [])
        blocks = plan.build(conf, [], [], datetime(2027, 1, 11, 9))['blocks']
        self.assertEqual((blocks[0]['title'], minutes(blocks[:1])), ('Statistics: past exam 1, timed', 180))
        self.assertEqual(len({b['start'].date() for b in blocks}), len(blocks))

    def test_low_score_brings_redos(self):
        conf = config(subjects=[subject(sheets=4, exams=2, exam='2027-01-20')])
        history = (done_sheets('got', (1, 2, 3)) + done_sheets('struggled', (4,))
                   + [record('st:exam:1', '2027-01-04T16:00', 'struggled', 180, 40)])
        keys = [b['key'] for b in plan.build(conf, history, [], datetime(2027, 1, 5, 9))['blocks'] if b['kind'] == 'redo']
        self.assertEqual(keys[0], 'st:sheet:4')
        all_got = done_sheets('got', (1, 2, 3, 4)) + history[-1:]
        keys = {b['key'] for b in plan.build(conf, all_got, [], datetime(2027, 1, 5, 9))['blocks'] if b['kind'] == 'redo'}
        self.assertEqual(keys, {'st:sheet:1', 'st:sheet:2', 'st:sheet:3'})

    def test_activity_on_preferred_day(self):
        blocks = plan.build(config(subjects=[], activities=[activity()]), [], [], NOW)['blocks']
        self.assertEqual([(b['key'], b['title'], b['start']) for b in blocks],
                         [('ru:act:2027-1:1', 'Running', at(6, 9))])

    def test_fixed_time_activity(self):
        conf = config(subjects=[], activities=[activity(at='19:00')])
        self.assertEqual(plan.build(conf, [], [], NOW)['blocks'][0]['start'], at(6, 19))
        lecture = [{'start': at(6, 18), 'end': at(6, 20), 'title': 'x'}]
        self.assertEqual(plan.build(conf, [], lecture, NOW)['blocks'], [])

    def test_study_leaves_room_for_activities(self):
        conf = config(activities=[activity(days=[0])])
        blocks = plan.build(conf, [], [], NOW)['blocks']
        self.assertEqual(blocks[0]['kind'], 'activity')
        self.assertEqual(blocks[1]['start'], at(4, 10, 15))

    def test_done_activity_counts(self):
        conf = config(subjects=[], activities=[activity()])
        done = [record('ru:act:2027-1:1', '2027-01-04T08:00', 'done', 60)]
        self.assertEqual(plan.build(conf, done, [], NOW)['blocks'], [])

    def test_skipped_activity_moves_then_drops(self):
        conf = config(subjects=[], activities=[activity()])
        skipped = [record('ru:act:2027-1:1', '2027-01-06T10:00', 'skip', 0)]
        blocks = plan.build(conf, skipped, [], at(6, 10))['blocks']
        self.assertEqual([b['start'] for b in blocks], [at(7, 9)])
        friday = [record('ru:act:2027-1:1', '2027-01-08T10:00', 'skip', 0)]
        self.assertEqual(plan.build(conf, friday, [], at(8, 10))['blocks'], [])

    def test_short_reports_hours(self):
        conf = config(week_hours=2, subjects=[subject(exam='2027-01-18')])
        self.assertEqual(plan.build(conf, [], [], NOW)['short'], {'st': 11.8})


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir, self.now, self.feed = Path(temp.name), NOW, calendar(WEEKLY)
        self.app = planner.App(str(self.dir), clock=lambda: self.now, fetch=self.fetch)
        self.app.save_config(config())

    def fetch(self, url):
        if self.feed is None:
            raise ConnectionError('down')
        return self.feed


class State(Base):
    def test_tick_announces_once(self):
        self.assertEqual(self.app.tick()['key'], 'st:sheet:1')
        self.assertIsNone(self.app.tick())
        self.assertEqual(self.app.view()['now']['start'], '2027-01-04T09:00')

    def test_answer_records_and_moves_on(self):
        self.app.tick()
        self.now = at(4, 10, 30)
        self.assertTrue(self.app.answer('st:sheet:1', 'got'))
        view = self.app.view()
        self.assertIsNone(view['now'])
        self.assertEqual(view['progress']['st']['done'], 1)

    def test_stale_or_double_answer_ignored(self):
        self.app.tick()
        self.assertFalse(self.app.answer('st:sheet:7', 'got'))
        self.assertTrue(self.app.answer('st:sheet:1', 'got'))
        self.assertFalse(self.app.answer('st:sheet:1', 'got'))
        self.assertEqual(len(self.app.state['history']), 1)

    def test_bad_answer_refused(self):
        self.app.tick()
        with self.assertRaises(ValueError):
            self.app.answer('st:sheet:1', 'done')

    def test_unfinished_counts_time_spent(self):
        self.app.tick()
        self.now = at(4, 9, 20)
        self.app.answer('st:sheet:1', 'unfinished')
        self.assertEqual(self.app.state['history'][0]['minutes'], 20)

    def test_unanswered_block_gives_way_to_next(self):
        self.app.save_config(config(subjects=[subject(start='2026-08-01')]))
        self.app.tick()
        self.now = at(4, 10, 40)
        self.assertIsNone(self.app.tick())                  # ended, but still waiting for an answer
        self.now = at(4, 10, 45)
        self.assertEqual(self.app.tick()['key'], 'st:sheet:2')
        self.assertEqual([r['result'] for r in self.app.state['history']], ['skip'])

    def test_shorten(self):
        self.app.tick()
        self.now = at(4, 9, 5)
        self.assertTrue(self.app.shorten('st:sheet:1'))
        self.assertEqual(self.app.view()['now']['end'], '2027-01-04T09:30')

    def test_bad_config_keeps_old_file(self):
        before = (self.dir / 'config.json').read_text()
        for bad in (config(windows={'0': [['10:00', '09:00']]}), config(subjects=[subject(difficulty=9)]),
                    config(subjects=[subject(exam='soon')]), config(ics_url='http://x.nl/a.ics'),
                    config(week_hours=None), {'nonsense': 1}):
            with self.assertRaises(ValueError):
                self.app.save_config(bad)
        self.assertEqual((self.dir / 'config.json').read_text(), before)

    def test_broken_calendar_uses_last_copy(self):
        self.app.save_config(config(ics_url='https://example.com/a.ics'))
        read = self.app.view()['calendar_read']
        self.feed, self.now = None, at(4, 11)
        self.app.tick()
        view = self.app.view()
        self.assertEqual(view['calendar_read'], read)
        self.assertEqual(len(self.app.lectures()), 1)

    def test_days_shown_up_and_done_today(self):
        self.app.save_config(config(subjects=[subject(sheets=1)]))
        self.assertFalse(self.app.view()['done_today'])
        self.app.tick()
        self.app.answer('st:sheet:1', 'got')
        view = self.app.view()
        self.assertEqual((view['done_today'], view['days_shown_up']), (True, 1))

    def test_finished_work_is_listed_for_today(self):
        self.app.save_config(config(subjects=[subject(start='2026-08-01')]))
        for when, result in ((at(4, 9), 'got'), (at(4, 11), 'skip'), (at(4, 13), 'unfinished')):
            self.now = when
            key = self.app.view()['now']['key']
            self.app.answer(key, result)
        self.assertEqual(self.app.view()['done'], [{'title': 'Statistics: sheet 1, without notes', 'start': '09:00'}])
        self.now = at(5, 9)
        self.assertEqual(self.app.view()['done'], [])

    def test_survives_restart(self):
        self.app.tick()
        again = planner.App(str(self.dir), clock=lambda: self.now, fetch=self.fetch)
        self.assertEqual(again.view()['now']['key'], 'st:sheet:1')
        self.assertIsNone(again.tick())


class Web(Base):
    def test_post_needs_header(self):
        server = planner.make_server(self.app, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f'http://127.0.0.1:{server.server_port}'
        body = json.dumps({'key': 'st:sheet:1', 'result': 'got'}).encode()
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(f'{url}/api/answer', body)
        self.assertEqual(caught.exception.code, 403)
        caught.exception.close()
        request = urllib.request.Request(f'{url}/api/answer', body, {'X-Planner': '1'})
        with urllib.request.urlopen(request) as response:
            self.assertEqual(json.load(response), {'ok': True})
        with urllib.request.urlopen(f'{url}/api/view') as response:
            self.assertEqual(json.load(response)['days_shown_up'], 1)


class Telegram(Base):
    def setUp(self):
        super().setUp()
        self.sent = []
        self.bot = planner.Bot('token', '42', self.app, call=lambda method, data: self.sent.append((method, data)))

    def press(self, data, chat=42):
        self.bot.handle({'callback_query': {'id': '1', 'data': data, 'message': {'chat': {'id': chat}}}})

    def texts(self):
        return [data['text'] for method, data in self.sent if method == 'sendMessage']

    def buttons(self):
        markup = json.loads(self.sent[-1][1]['reply_markup'])
        return [b for row in markup['inline_keyboard'] for b in row]

    def test_announce_buttons(self):
        self.bot.announce(self.app.tick())
        self.assertEqual(self.texts()[-1], 'Statistics: sheet 1, without notes\n09:00\u201310:30')
        self.assertEqual([b['text'] for b in self.buttons()],
                         ['Got it', 'Struggled', "Couldn't", 'Not finished', 'Skip', 'Just 25 min'])
        self.assertTrue(all(len(b['callback_data'].encode()) <= 64 for b in self.buttons()))

    def test_exam_buttons_record_score(self):
        self.app.save_config(config(subjects=[subject(sheets=0, exams=1, exam='2027-01-20')]))
        self.bot.announce(self.app.tick())
        self.assertEqual([b['text'] for b in self.buttons()],
                         ['<40', '40\u201359', '60\u201379', '80+', 'Not finished', 'Skip'])
        self.press(self.buttons()[1]['callback_data'])
        self.assertEqual((self.app.state['history'][0]['result'], self.app.state['history'][0]['score']),
                         ('struggled', 50))

    def test_button_records(self):
        self.app.save_config(config(subjects=[subject(sheets=1)]))
        self.app.tick()
        self.press('got|st:sheet:1')
        self.assertEqual(self.app.state['history'][0]['result'], 'got')
        self.assertIn("That's today done. The evening is yours.", self.texts())

    def test_other_chat_ignored(self):
        self.app.tick()
        self.press('got|st:sheet:1', chat=7)
        self.assertEqual((self.app.state['history'], self.sent), ([], []))

    def test_stale_button(self):
        self.app.tick()
        self.press('got|st:sheet:9')
        self.press('nonsense')
        self.assertEqual(self.texts(), ['Already sorted.', 'Already sorted.'])

    def test_recap_once_and_never_empty(self):
        sunday = datetime(2027, 1, 10, 18, 0)
        self.assertIsNone(self.bot.recap(sunday))
        self.app.state['history'] = [record('st:sheet:1', '2027-01-04T10:30', 'got', 90),
                                     record('ru:act:2027-1:1', '2027-01-06T18:00', 'done', 60),
                                     record('st:sheet:2', '2027-01-07T10:30', 'skip', 0)]
        self.assertIsNone(self.bot.recap(datetime(2027, 1, 10, 17, 59)))
        self.assertEqual(self.bot.recap(sunday), 'Your week: 1 sheet, 1 activity, 2.5 hours. Nicely done.')
        self.assertIsNone(self.bot.recap(sunday))


if __name__ == '__main__':
    unittest.main()
