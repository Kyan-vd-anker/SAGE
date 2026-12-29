import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'homelab' / 'planner'))
import ics  # noqa: E402
import plan  # noqa: E402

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


if __name__ == '__main__':
    unittest.main()
