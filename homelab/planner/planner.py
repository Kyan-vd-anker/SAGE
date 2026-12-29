"""The study planner: keeps the settings and answers, and serves one page."""
import json
import os
import threading
import uuid
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import ics
import plan

STAMP = '%Y-%m-%dT%H:%M'
STUDY = ('got', 'struggled', 'couldnt', 'unfinished', 'skip')
ACTIVITY = ('done', 'skip')
EMPTY = {'week_hours': 20, 'windows': {str(day): [['09:00', '18:00']] for day in range(5)}, 'busy': [],
         'ics_url': '', 'subjects': [], 'activities': []}


def _load(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return default


def _write(path, text):
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(text, encoding='utf-8')
    os.replace(temp, path)


def _pack(block):
    return block and dict(block, start=block['start'].strftime(STAMP), end=block['end'].strftime(STAMP))


def _unpack(block):
    return block and dict(block, start=datetime.strptime(block['start'], STAMP),
                          end=datetime.strptime(block['end'], STAMP))


def _number(value, low, high, label, kind=int):
    if isinstance(value, bool) or not isinstance(value, (int, float) if kind is float else int) \
            or not low <= value <= high:
        raise ValueError(f'{label} must be between {low} and {high}.')
    return value


def _span(start, end, label):
    try:
        a, b = datetime.strptime(start, '%H:%M'), datetime.strptime(end, '%H:%M')
    except (TypeError, ValueError):
        raise ValueError(f'{label}: use times like 09:00.') from None
    if a >= b:
        raise ValueError(f'{label}: the end must be after the start.')
    return a.strftime('%H:%M'), b.strftime('%H:%M')


def _name(value, label):
    value = str(value or '').strip()[:60]
    if not value:
        raise ValueError(f'{label} needs a name.')
    return value


def _ident(value, taken):
    value = value if isinstance(value, str) and value.isalnum() and len(value) <= 12 else ''
    while not value or value in taken:
        value = uuid.uuid4().hex[:6]
    taken.add(value)
    return value


def clean(new):
    """The settings as they will be saved, or ValueError with a message for the person."""
    try:
        taken = set()
        windows = {}
        for day, spans in new['windows'].items():
            if str(day) not in '0123456' or len(str(day)) != 1:
                raise ValueError('Unknown weekday.')
            windows[str(day)] = [list(_span(a, b, 'Free time')) for a, b in spans]
        busy = []
        for slot in new['busy']:
            a, b = _span(slot['start'], slot['end'], 'Busy time')
            busy.append({'day': _number(slot['day'], 0, 6, 'Day'), 'start': a, 'end': b,
                         'name': str(slot.get('name') or '')[:60]})
        url = str(new['ics_url'] or '').strip()
        if url:
            url = 'https://' + url.split('://', 1)[1] if url.lower().startswith(('webcal://', 'webcals://')) else url
            ics._validate_ics_url(url)
        subjects = []
        for s in new['subjects']:
            name = _name(s.get('name'), 'Every subject')
            try:
                exam, start = (date.fromisoformat(s[k]).isoformat() for k in ('exam', 'start'))
            except (TypeError, ValueError, KeyError):
                raise ValueError(f'{name}: pick the exam date and the course start date.') from None
            item = {'id': _ident(s.get('id'), taken), 'name': name, 'match': str(s.get('match') or '').strip()[:60],
                    'difficulty': _number(s.get('difficulty'), 1, 5, f'{name}: difficulty'),
                    'exam': exam, 'start': start}
            for key, label in (('sheets', 'sheets'), ('exams', 'past exams'), ('sheets_done', 'sheets done'),
                               ('exams_done', 'past exams done')):
                item[key] = _number(s.get(key, 0), 0, 100, f'{name}: {label}')
            subjects.append(item)
        activities = []
        for a in new['activities']:
            name = _name(a.get('name'), 'Every activity')
            at = _span(a['at'], '23:59', name)[0] if a.get('at') else None
            activities.append({'id': _ident(a.get('id'), taken), 'name': name,
                               'per_week': _number(a.get('per_week'), 1, 7, f'{name}: times a week'),
                               'minutes': _number(a.get('minutes'), 5, 600, f'{name}: minutes'),
                               'days': sorted({_number(d, 0, 6, 'Day') for d in a.get('days', [])}), 'at': at})
        return {'week_hours': _number(new['week_hours'], 0, 100, 'Study hours a week', float), 'windows': windows,
                'busy': busy, 'ics_url': url, 'subjects': subjects, 'activities': activities}
    except (KeyError, TypeError, AttributeError):
        raise ValueError('The settings are incomplete.') from None


class App:
    """All state. Callers in several threads hold self.lock."""

    def __init__(self, data_dir, clock=datetime.now, fetch=ics.fetch):
        self.dir, self.clock, self.fetch = Path(data_dir), clock, fetch
        self.dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.config = _load(self.dir / 'config.json', EMPTY)
        self.state = _load(self.dir / 'state.json', {'history': [], 'current': None})
        self.fetched = None

    def save_state(self):
        _write(self.dir / 'state.json', json.dumps(self.state))

    def save_config(self, new):
        cleaned = clean(new)
        with self.lock:
            moved = cleaned['ics_url'] != self.config['ics_url']
            self.config = cleaned
            _write(self.dir / 'config.json', json.dumps(cleaned, indent=1))
            if moved:
                (self.dir / 'calendar.ics').unlink(missing_ok=True)
                self.state.pop('calendar_read', None)
                self.fetched = None
            # a block that came from the old settings may no longer exist
            self.state['current'] = None
            self.save_state()
        self.refresh()
        return cleaned

    def refresh(self):
        """Read the calendar again, at most once an hour. The lock is not held while the network is slow."""
        url, now = self.config['ics_url'], self.clock()
        if not url or (self.fetched and now - self.fetched < timedelta(hours=1)):
            return
        self.fetched = now
        try:
            text = self.fetch(url)
            ics.parse(text, now, now + timedelta(days=8))
        except (ValueError, ConnectionError) as exc:
            print(f'Calendar not read: {type(exc).__name__}', flush=True)
            return
        with self.lock:
            if url == self.config['ics_url']:
                _write(self.dir / 'calendar.ics', text)
                self.state['calendar_read'] = now.strftime(STAMP)
                self.save_state()

    def lectures(self):
        try:
            text = (self.dir / 'calendar.ics').read_text(encoding='utf-8')
        except FileNotFoundError:
            return []
        today = self.clock().date()
        monday = datetime.combine(today - timedelta(days=today.weekday()), datetime.min.time())
        return ics.parse(text, monday, monday + timedelta(days=7))      # this week is all the plan needs

    def _plan(self, lectures, now, current=None):
        return plan.build(self.config, self.state['history'], lectures, now, current)

    def _record(self, block, result, at, minutes, score=None):
        self.state['history'].append({'key': block['key'], 'at': at.strftime(STAMP), 'result': result,
                                      'minutes': minutes, 'score': score})
        self.state['current'] = None
        self.save_state()

    def _current(self, lectures):
        """The block that is on now. It waits for an answer until the next one is due."""
        now = self.clock()
        current = _unpack(self.state['current'])
        if current:
            later = self._plan(lectures, current['start'], current)['blocks'][1:]
            if now.date() == current['start'].date() and not (later and later[0]['start'] <= now):
                return current
            self._record(current, 'skip', current['end'], 0)    # no answer
        blocks = self._plan(lectures, now)['blocks']
        if blocks and blocks[0]['start'] <= now:
            self.state['current'] = _pack(blocks[0])
            self.save_state()
            return blocks[0]
        return None

    def tick(self):
        """The current block, the first time it is seen here; otherwise None."""
        self.refresh()
        with self.lock:
            current = self._current(self.lectures())
            if not current:
                return None
            mark = f"{current['key']}@{current['start'].strftime(STAMP)}"
            if self.state.get('announced') == mark:
                return None
            self.state['announced'] = mark
            self.save_state()
            return current

    def answer(self, key, result, score=None):
        """True if it was recorded; False for a block that is not the current one."""
        with self.lock:
            current = self._current(self.lectures())
            if not current or current['key'] != key:
                return False
            if result not in (ACTIVITY if current['kind'] == 'activity' else STUDY):
                raise ValueError('That answer does not fit this block.')
            if current['kind'] == 'exam' and result not in ('skip', 'unfinished'):
                _number(score, 0, 100, 'Score', float)
            else:
                score = None
            now = self.clock()
            minutes = max(0, plan._mins(current['start'], current['end']))
            if result == 'unfinished':
                minutes = max(0, min(minutes, plan._mins(current['start'], now)))
            self._record(current, result, now, 0 if result == 'skip' else minutes, score)
            return True

    def shorten(self, key):
        """Tired: end the current study block 25 minutes from now."""
        with self.lock:
            current = self._current(self.lectures())
            if not current or current['key'] != key or current['kind'] == 'activity':
                return False
            current['end'] = min(current['end'], self.clock().replace(second=0, microsecond=0) + timedelta(minutes=25))
            self.state['current'] = _pack(current)
            self.save_state()
            return True

    def view(self):
        with self.lock:
            lectures = self.lectures()
            current = self._current(lectures)
            now, history = self.clock(), self.state['history']
            result = self._plan(lectures, now, current)
            ahead = result['blocks'][1:] if current else result['blocks']
            today = [b for b in ahead if b['start'].date() == now.date()]
            shown = {r['at'][:10] for r in history if r['result'] != 'skip'}
            return {'now': _pack(current), 'today': [_pack(b) for b in today],
                    'week': [_pack(b) for b in result['blocks']],
                    'done_today': not current and not today and now.date().isoformat() in shown,
                    'short': result['short'], 'progress': result['progress'], 'days_shown_up': len(shown),
                    'calendar_read': self.state.get('calendar_read')}


def make_server(app, port):
    page = (Path(__file__).parent / 'index.html')

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, kind='application/json'):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            try:
                if self.path == '/' and page.exists():
                    return self._send(200, page.read_bytes(), 'text/html; charset=utf-8')
                if self.path == '/api/view':
                    return self._send(200, app.view())
                if self.path == '/api/config':
                    return self._send(200, app.config)
                self._send(404, {'error': 'Not found'})
            except Exception as exc:
                print(f'{self.path}: {type(exc).__name__}', flush=True)
                self._send(500, {'error': 'Something went wrong. See the log.'})

        def do_POST(self):
            # A custom header forces a CORS preflight, so other websites cannot change the plan.
            if self.headers.get('X-Planner') != '1':
                return self._send(403, {'error': 'Missing X-Planner header'})
            try:
                length = int(self.headers.get('Content-Length') or 0)
                if not 0 <= length <= 65536:
                    raise ValueError('Too large.')
                args = json.loads(self.rfile.read(length) or b'{}')
                if self.path == '/api/config':
                    return self._send(200, app.save_config(args))
                if self.path == '/api/answer':
                    return self._send(200, {'ok': app.answer(args.get('key'), args.get('result'), args.get('score'))})
                if self.path == '/api/shorten':
                    return self._send(200, {'ok': app.shorten(args.get('key'))})
                self._send(404, {'error': 'Not found'})
            except (ValueError, AttributeError) as exc:
                self._send(400, {'error': str(exc) if isinstance(exc, ValueError) else 'Bad request.'})
            except Exception as exc:
                print(f'{self.path}: {type(exc).__name__}', flush=True)
                self._send(500, {'error': 'Something went wrong. See the log.'})

    return ThreadingHTTPServer(('0.0.0.0', port), Handler)     # published on 127.0.0.1 only (compose.yml)


def main():
    env = os.environ.get
    app = App(env('DATA_DIR') or str(Path(__file__).parent / 'data'))
    make_server(app, int(env('PORT') or 8000)).serve_forever()


if __name__ == '__main__':
    main()
