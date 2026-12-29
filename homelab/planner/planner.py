"""The study planner: keeps the settings and answers, and serves one page."""
import json
import os
import threading
import time
import urllib.parse
import urllib.request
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


def _mark(stamp):
    """A block's start as MMDDHHMM, short enough for a Telegram button."""
    return ''.join(c for c in str(stamp) if c.isdigit())[-8:]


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
            if at and not a.get('days'):
                raise ValueError(f'{name}: pick the days for its fixed time.')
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
                self.state.pop('calendar_error', None)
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
        except Exception as exc:        # a cut-off download is not an OSError
            print(f'Calendar not read: {type(exc).__name__}', flush=True)
            with self.lock:
                self.state['calendar_error'] = True
                self.save_state()
            return
        with self.lock:
            if url == self.config['ics_url']:
                _write(self.dir / 'calendar.ics', text)
                self.state['calendar_read'] = now.strftime(STAMP)
                self.state['calendar_error'] = False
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

    def _record(self, block, result, at, minutes, score=None, lapsed=False):
        record = {'key': block['key'], 'at': at.strftime(STAMP), 'result': result, 'minutes': minutes,
                  'score': score, 'title': block['title'], 'start': block['start'].strftime('%H:%M')}
        if lapsed:      # nobody answered; a later answer the same day replaces this
            record.update(lapsed=True, kind=block['kind'], mark=_mark(block['start'].strftime(STAMP)),
                          length=plan._mins(block['start'], block['end']))
        self.state['history'].append(record)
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
            self._record(current, 'skip', current['end'], 0, lapsed=True)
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

    @staticmethod
    def _checked(kind, result, score):
        if result not in (ACTIVITY if kind == 'activity' else STUDY):
            raise ValueError('That answer does not fit this block.')
        if kind == 'exam' and result not in ('skip', 'unfinished'):
            return _number(score, 0, 100, 'Score', float)
        return None

    def _missed(self):
        """Today's blocks that ended without an answer."""
        today = self.clock().date().isoformat()
        return [r for r in self.state['history'] if r.get('lapsed') and r['at'][:10] == today]

    def _matches(self, block, key, start):
        return block and block['key'] == key and (not start or _mark(start) == _mark(block['start'].strftime(STAMP)))

    def answer(self, key, result, score=None, start=None):
        """True if it was recorded. `start` tells an old button apart from today's block."""
        with self.lock:
            current = self._current(self.lectures())
            if not self._matches(current, key, start):
                late = next((r for r in self._missed() if r['key'] == key
                             and (not start or r['mark'] == _mark(start))), None)
                if not late:
                    return False
                score = self._checked(late['kind'], result, score)
                late.update(result=result, score=score, minutes=0 if result == 'skip' else late['length'])
                del late['lapsed']
                self.save_state()
                return True
            score = self._checked(current['kind'], result, score)
            now = self.clock()
            minutes = max(0, plan._mins(current['start'], current['end']))
            if current['kind'] != 'activity':       # the time really spent, never more than the block
                minutes = max(0, min(minutes, plan._mins(current['start'], now)))
            self._record(current, result, now, 0 if result == 'skip' else minutes, score)
            return True

    def shorten(self, key, start=None):
        """Tired: end the current study block 25 minutes from now."""
        with self.lock:
            current = self._current(self.lectures())
            if not self._matches(current, key, start) or current['kind'] == 'activity':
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
            done = [{'title': r['title'], 'start': r['start']} for r in history
                    if r['at'][:10] == now.date().isoformat() and r['result'] in (*plan.FINISHED, 'done')]
            missed = [{'key': r['key'], 'title': r['title'], 'start': f"{r['at'][:10]}T{r['start']}", 'kind': r['kind']}
                      for r in self._missed()]
            return {'now': _pack(current), 'done': done, 'missed': missed,
                    'calendar_error': bool(self.config['ics_url'] and self.state.get('calendar_error')), 'today': [_pack(b) for b in today],
                    'week': [_pack(b) for b in result['blocks']],
                    'done_today': not current and not today and now.date().isoformat() in shown,
                    'short': result['short'], 'progress': result['progress'], 'days_shown_up': len(shown),
                    'calendar_read': self.state.get('calendar_read')}


CHEERS = ('Nice. That one counts.', 'Done. Future you says thanks.', 'Good work, that was the hard part.',
          'Another one behind you.')


def _count(number, word, plural=None):
    return f'{number} {word if number == 1 else plural or word + "s"}'


class Bot:
    """Its own Telegram bot: one message when a block starts, answered with a button."""

    def __init__(self, token, chat_id, app, call=None):
        self.token, self.chat_id, self.app = token, str(chat_id), app
        self.call = call or self._call

    def _call(self, method, data):
        url = f'https://api.telegram.org/bot{self.token}/{method}'
        with urllib.request.urlopen(url, urllib.parse.urlencode(data).encode(), timeout=35) as response:
            return json.load(response)['result']

    def say(self, text, rows=None):
        data = {'chat_id': self.chat_id, 'text': text}
        if rows:
            data['reply_markup'] = json.dumps({'inline_keyboard': [
                [{'text': label, 'callback_data': code} for label, code in row] for row in rows]})
        self.call('sendMessage', data)

    def announce(self, block):
        key = f"{block['key']}|{_mark(block['start'].strftime(STAMP))}"
        if block['kind'] == 'activity':
            rows = [[('Done', f'done|{key}'), ('Skip', f'skip|{key}')]]
        elif block['kind'] == 'exam':
            rows = [[('<40', f's30|{key}'), ('40\u201359', f's50|{key}'), ('60\u201379', f's70|{key}'),
                     ('80+', f's90|{key}')],
                    [('Not finished', f'unfinished|{key}'), ('Skip', f'skip|{key}')]]
        else:
            rows = [[('Got it', f'got|{key}'), ('Struggled', f'struggled|{key}'), ("Couldn't", f'couldnt|{key}')],
                    [('Not finished', f'unfinished|{key}'), ('Skip', f'skip|{key}'), ('Just 25 min', f'short|{key}')]]
        self.say(f"{block['title']}\n{block['start']:%H:%M}\u2013{block['end']:%H:%M}", rows)

    def handle(self, update):
        query = update.get('callback_query') or {}
        if str(query.get('message', {}).get('chat', {}).get('id')) != self.chat_id:
            return
        try:
            self.call('answerCallbackQuery', {'callback_query_id': query['id']})
        except Exception as exc:        # only stops the button's spinner; the answer still counts
            print(f'Telegram: {type(exc).__name__}', flush=True)
        result, key, start = (str(query.get('data', '')).split('|') + ['', ''])[:3]
        score = None
        if result.startswith('s') and result[1:].isdigit():
            score = int(result[1:])
            result = 'got' if score >= 60 else 'struggled'
        try:
            if result == 'short':
                ok = self.app.shorten(key, start)
                reply = 'Just 25 minutes. Starting is the hard bit.'
            else:
                ok = self.app.answer(key, result, score, start)
                if ok and result == 'skip':
                    reply = 'Fine. It moves, nothing is lost.'
                elif ok:
                    reply = CHEERS[len(self.app.state['history']) % len(CHEERS)]
        except ValueError:
            ok = False
        self.say(reply if ok else 'Already sorted.')
        if ok and result != 'short' and self.app.view()['done_today']:
            self.say("That's today done. The evening is yours.")

    def recap(self, now):
        """Sunday evening, once: what got done. Nothing done means no message."""
        week = '{}-{}'.format(*now.isocalendar())
        with self.app.lock:
            if now.weekday() != 6 or now.hour < 18 or self.app.state.get('recap') == week:
                return None
            monday = (now.date() - timedelta(days=6)).isoformat()
            done = [r for r in self.app.state['history'] if r['at'][:10] >= monday and r['result'] != 'skip']
            if not done:
                return None
            finished = [r for r in done if r['result'] != 'unfinished']
            parts = [_count(n, *word) for n, word in (
                (sum(':sheet:' in r['key'] for r in finished), ('sheet',)),
                (sum(':exam:' in r['key'] for r in finished), ('past exam',)),
                (sum(':act:' in r['key'] for r in finished), ('activity', 'activities'))) if n]
            parts.append(_count(round(sum(r['minutes'] for r in done) / 60, 1), 'hour'))
            self.app.state['recap'] = week
            self.app.save_state()
            return f"Your week: {', '.join(parts)}. Nicely done."

    def poll(self):
        while True:
            try:
                updates = self.call('getUpdates', {'offset': self.app.state.get('offset', 0), 'timeout': 25,
                                                   'allowed_updates': '["callback_query"]'})
                for update in updates:
                    with self.app.lock:
                        self.app.state['offset'] = update['update_id'] + 1
                        self.app.save_state()
                    self.handle(update)
            except Exception as exc:        # the URL holds the token, so never print the exception's text
                print(f'Telegram: {type(exc).__name__}', flush=True)
                time.sleep(10)


def ticker(app, bot):
    """Keeps the calendar fresh and tells the phone when a block starts."""
    while True:
        try:
            block = app.tick()
            if bot:
                if block:
                    bot.announce(block)        # shortcut: a message lost to a dead connection is not resent
                text = bot.recap(app.clock())
                if text:
                    bot.say(text)
        except Exception as exc:
            print(f'Tick: {type(exc).__name__}', flush=True)
        time.sleep(30)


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
                    return self._send(200, {'ok': app.answer(args.get('key'), args.get('result'), args.get('score'),
                                                              args.get('start'))})
                if self.path == '/api/shorten':
                    return self._send(200, {'ok': app.shorten(args.get('key'), args.get('start'))})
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
    token, chat = env('TELEGRAM_BOT_TOKEN'), env('TELEGRAM_CHAT_ID')
    bot = Bot(token, chat, app) if token and chat else None
    if bot:
        threading.Thread(target=bot.poll, daemon=True).start()
    threading.Thread(target=ticker, args=(app, bot), daemon=True).start()
    make_server(app, int(env('PORT') or 8000)).serve_forever()


if __name__ == '__main__':
    main()
