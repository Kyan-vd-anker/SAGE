import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / 'homelab' / 'planner'))
import ics  # noqa: E402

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


if __name__ == '__main__':
    unittest.main()
