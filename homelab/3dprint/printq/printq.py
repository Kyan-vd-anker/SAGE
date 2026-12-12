"""Print queue and web page for one Klipper + OctoPrint printer on a smart plug. Models are sliced first (slicer.py).

It owns the whole unattended sequence: power on, FIRMWARE_RESTART, connect, print, cool down, clear the bed
(by hand, or by pushing the part off), next job, and power off when idle and cold.
It is the only thing that talks to the plug (a Tuya plug takes one local session).
"""
import json
import os
import queue
import shutil
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import energy
import settings
import slicer

GCODE = ('.gcode', '.gco', '.gc')
CLEAR_BY_HAND = 'Clear the bed, then press "Bed is clear".'
BUSY = ('print', 'paus', 'resum', 'cancel', 'finish', 'start')

COOL_HOTEND = 50      # never cut power above this: the hotend fan stops and heat creeps up
COOL_BED = 30         # parts let go of a PEI plate once it is cold
MIN_EJECT_HEIGHT = 20  # shorter parts cannot be pushed
# The head comes down at Y230, behind the part. Its probe and fan shroud stick out in front of the nozzle, so the
# part must end well before that: 230 - (nozzle to front of the toolhead) - 10. Measure, then set EJECT_MAX_Y.
EJECT_MAX_Y = float(os.environ.get('EJECT_MAX_Y') or 170)
READY_TIMEOUT = 300
UNKNOWN_LENGTH = 7200  # assumed print time when the G-code does not say


def eject_gcode(area):
    """G-code that pushes the finished part off the front of the bed, or None if it is not safe to try."""
    try:
        min_x, max_x, max_y, height = (float(area[k]) for k in ('minX', 'maxX', 'maxY', 'maxZ'))
    except (KeyError, TypeError, ValueError):
        return None
    if not (MIN_EJECT_HEIGHT <= height <= 230 and 0 <= min_x <= max_x <= 230 and max_y <= EJECT_MAX_Y):
        return None
    lanes = [min_x + 15 * i for i in range(int((max_x - min_x) // 15) + 1)] + [max_x]
    above = height + 10
    lines = ['G90', f'G1 Z{above:.1f} F600']
    for x in lanes:
        lines += [f'G1 X{x:.1f} F6000', 'G1 Y230 F6000', 'G1 Z5 F600', 'G1 Y-10 F1500', f'G1 Z{above:.1f} F600']
    return '\n'.join(lines + ['M400'])


class Runner:
    """The state machine. tick() does at most one step and never blocks on waiting."""

    def __init__(self, octo, klip, plug, path, idle_minutes=15, auto_eject=False, clock=time.monotonic,
                 planner=None, wall=time.time):
        # planner picks when a job that is not "print now" starts; its times are wall-clock, self.clock is not.
        self.planner, self.wall = planner, wall
        self.octo, self.klip, self.plug, self.path, self.clock = octo, klip, plug, Path(path), clock
        self.idle_seconds, self.auto_eject = idle_minutes * 60, auto_eject
        try:
            self.data = json.loads(self.path.read_text())
        except FileNotFoundError:
            self.data = {'items': [], 'hold': None, 'eject': None, 'external': False}
        self.message = ''
        self.job = {}
        self.plug_state = (None, None)     # (on, watts): the plug is slow and takes one caller, so only tick() reads it
        self.data.setdefault('totals', {'done': 0, 'failed': 0, 'seconds': 0, 'grams': 0})
        self.idle_since = clock()
        self.starting_since = None
        self.restart_at = None      # set after a power-on: restart Klipper once the board has booted
        self.restarted_at = -1e9
        self.started_at = -1e9

    def save(self):
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data))
        tmp.replace(self.path)

    # ---- queue

    def add(self, path, now=False):
        path = str(path or '').strip().lstrip('/')
        if not path.lower().endswith(GCODE) or '..' in path.split('/'):
            raise ValueError('Give the path of a G-code file in the OctoPrint library.')
        info = self.octo.file(path)        # raises if it does not exist
        item = {'path': path, 'status': 'queued', 'now': bool(now)}
        seconds = (info.get('gcodeAnalysis') or {}).get('estimatedPrintTime')
        if seconds:
            item['seconds'] = int(seconds)
        return self._append(item)

    def _append(self, item):
        item['id'] = uuid.uuid4().hex[:8]
        item['added'] = self.wall()
        self.data['items'].append(item)
        self.save()
        return item

    def add_model(self, name, chosen, now=False):
        """A model waiting to be sliced; it keeps its place in the queue meanwhile."""
        return self._append({'path': name, 'status': 'slicing', 'options': chosen, 'now': bool(now)})

    def find(self, item_id):
        return next((i for i in self.data['items'] if i['id'] == item_id), None)

    def sliced(self, item_id, path=None, stats=None, error=None):
        item = self.find(item_id)
        if not item:                # removed while it was being sliced
            return
        if error:
            item.update(status='failed', error=error)
        else:
            item.update(status='queued', path=path, **(stats or {}))
        self.save()

    def start_now(self, item_id):
        item = self.find(item_id)
        if not item or item['status'] not in ('queued', 'slicing'):
            raise ValueError('No such waiting job.')
        item['now'] = True
        self.starting_since = None
        self.save()

    def replan(self):
        """Forget planned times (the settings changed)."""
        for item in self.data['items']:
            item.pop('start_at', None)

    def _plan(self):
        """Give every waiting job a start time. A plan is kept until new forecasts arrive, so it cannot drift,
        and redone if it was missed by an hour (the printer was busy or the bed not cleared)."""
        if not self.planner:
            return
        now = self.wall()
        for item in self.data['items']:
            if item['status'] != 'queued' or item.get('now'):
                continue
            stale = (item.get('planned_with') != self.planner.version and item.get('start_at', 0) > now) \
                or now - item.get('start_at', now) > energy.HOUR
            if 'start_at' not in item or stale:
                added = item.get('added', now)
                item['start_at'], item['why'] = self.planner.plan(item.get('seconds') or UNKNOWN_LENGTH, added)
                item['planned_with'] = self.planner.version

    def _next(self):
        """The job to start now, or None. "Print now" jobs go first; a job waiting for cheap power blocks nobody."""
        waiting = [i for i in self.data['items'] if i['status'] in ('queued', 'slicing')]
        urgent = next((i for i in waiting if i.get('now') or not self.planner), None)
        if urgent:                  # a model still being sliced keeps its turn
            return urgent if urgent['status'] == 'queued' else None
        return next((i for i in waiting if i['status'] == 'queued' and i.get('start_at', 0) <= self.wall()), None)

    def remove(self, item_id):
        kept = [i for i in self.data['items'] if i['id'] != item_id or i['status'] == 'printing']
        if len(kept) == len(self.data['items']):
            raise ValueError('No such job, or it is printing now (cancel that in OctoPrint).')
        self.data['items'] = kept
        self.save()

    def bed_clear(self):
        self.data['hold'] = None
        self.data['eject'] = None
        self.starting_since = None
        self.save()

    def power(self, on):
        if not on:
            temps = self.klip.temps()
            if self._busy(self.octo.job()['state']) or (temps and temps['hotend'] >= COOL_HOTEND):
                raise ValueError('The printer is printing or the hotend is still hot. Power stays on.')
            self.octo.disconnect()
        was_off = self.plug.is_on() is False
        if not self.plug.set(on):
            raise ValueError('The smart plug did not answer.')
        self.idle_since = self.clock()
        self.plug_state = (on, self.plug_state[1] if on else None)
        if on and was_off:          # never restart Klipper under a running print
            self.restart_at = self.clock() + 10

    # ---- the loop

    @staticmethod
    def _busy(state):
        return state.lower().startswith(BUSY)

    def _current(self, status):
        return next((i for i in self.data['items'] if i['status'] == status), None)

    def tick(self):
        now = self.clock()
        self._plan()
        self.plug_state = (self.plug.is_on(), self.plug.watts())
        if self.restart_at is not None and now >= self.restart_at:
            self.klip.restart()     # the board lost power: Klipper needs a restart to pick it up again
            self.restart_at, self.restarted_at = None, now
        try:
            job = self.octo.job()
        except Exception as exc:
            self.message = ('OctoPrint needs a key: create one in OctoPrint and put it in .env (see the README).'
                            if getattr(exc, 'code', None) == 403 else f'OctoPrint unreachable: {exc}')
            self.job = {}
            return
        self.job = job
        busy = self._busy(job['state'])
        current = self._current('printing')
        if current:
            self.message = f"Printing {current['path']}"
            if busy:
                self.idle_since = now
            elif now - self.started_at >= 20:      # OctoPrint needs a moment to report a new job as printing
                self._finish(current, job)
            return
        if busy:
            self.data['external'] = True
            self.idle_since = now
            self.message = 'Printing a job started in OctoPrint'
            return
        if self.data.get('external'):
            self.data.update(external=False, hold='A print started in OctoPrint ended. ' + CLEAR_BY_HAND)
            self.idle_since = now
            self.save()
        if self.data.get('eject'):
            self._eject()
            return
        nxt = self._next()
        if nxt and not self.data['hold']:
            self._start(nxt, job)
            return
        self.starting_since = None
        self.message = self.data['hold'] or 'Idle'
        self._power_off_when_idle()

    def _finish(self, item, job):
        done = (job.get('completion') or 0) >= 99.5
        item['status'] = 'done' if done else 'failed'
        totals = self.data['totals']
        totals[item['status']] += 1
        totals['seconds'] += int(job.get('print_time') or (item.get('seconds', 0) if done else 0))
        if done:
            totals['grams'] += item.get('grams', 0)
        gcode = None
        if done and self.auto_eject:
            try:
                gcode = eject_gcode(self.octo.file(item['path']).get('gcodeAnalysis', {}).get('printingArea'))
            except Exception:
                pass
        if gcode:
            self.data['eject'] = gcode
        else:
            self.data['hold'] = (CLEAR_BY_HAND if done else f"{item['path']} did not finish. " + CLEAR_BY_HAND)
        # Keep the history short.
        finished = [i for i in self.data['items'] if i['status'] in ('done', 'failed')][:-10]
        self.data['items'] = [i for i in self.data['items'] if i not in finished]
        self.idle_since = self.clock()
        self.save()

    def _eject(self):
        temps = self.klip.temps()
        if self.klip.state() != 'ready' or not temps or temps['homed'] != 'xyz':
            # Never guess where the head is: without a homed printer a person clears the bed.
            self.data.update(eject=None, hold='Could not push the part off safely. ' + CLEAR_BY_HAND)
        elif temps['bed'] > COOL_BED:
            self.message = f"Cooling before ejecting (bed {temps['bed']:.0f} C)"
            return
        else:
            gcode = self.data['eject']
            self.data.update(eject=None, hold='Ejecting was interrupted. ' + CLEAR_BY_HAND)
            self.save()                     # if we die halfway, a person has to look
            self.klip.gcode(gcode)
            self.data['hold'] = None
        self.idle_since = self.clock()
        self.save()

    def _start(self, item, job):
        now = self.clock()
        if self.starting_since is None:
            self.starting_since = now
        if now - self.starting_since > READY_TIMEOUT:
            self.data['hold'] = 'The printer did not become ready in 5 minutes. Check it, then press "Bed is clear".'
            self.starting_since = None
            self.save()
            return
        self.message = f"Getting the printer ready for {item['path']}"
        if self.plug.is_on() is False:
            if self.plug.set(True):
                self.restart_at = now + 10
            return
        if self.restart_at is not None:
            return
        state = self.klip.state()
        if state != 'ready':
            if state in ('shutdown', 'error') and now - self.restarted_at > 30:
                self.klip.restart()
                self.restarted_at = now
            return
        if job['state'] != 'Operational':
            self.octo.connect()
            return
        self.octo.start(item['path'])
        item['status'] = 'printing'
        self.started_at, self.starting_since = now, None
        self.save()

    def _power_off_when_idle(self):
        if self.plug.is_on() is not True:
            return
        temps = self.klip.temps()
        if not temps:               # temperature unknown: leave it on
            return
        if temps['heating']:
            self.idle_since = self.clock()
        elif self.clock() - self.idle_since >= self.idle_seconds and temps['hotend'] < COOL_HOTEND:
            self.octo.disconnect()
            self.plug.set(False)

    def status(self):
        temps = self.klip.temps() or {}
        return {'items': self.data['items'], 'hold': self.data['hold'], 'message': self.message,
                'power': self.plug_state[0], 'watts': self.plug_state[1], 'job': self.job, 'totals': self.data['totals'],
                'auto_eject': self.auto_eject, 'energy': self.planner.info() if self.planner else None,
                **{k: temps.get(k) for k in ('hotend', 'hotend_target', 'bed', 'bed_target')}}


# ------------------------------------------------------------------ the three devices

class OctoPrint:
    def __init__(self, url, key):
        self.url, self.key = url.rstrip('/'), key

    def _request(self, path, payload=None, data=None, content_type='application/json'):
        if payload is not None:
            data = json.dumps(payload).encode()
        request = urllib.request.Request(self.url + path, data=data, headers={'X-Api-Key': self.key, 'Content-Type': content_type})
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
        return json.loads(raw) if raw else {}

    @staticmethod
    def _quote(path):
        return urllib.parse.quote(path, safe='/')

    def job(self):
        data = self._request('/api/job')
        progress = data.get('progress') or {}
        return {'state': str(data.get('state') or 'Offline'), 'completion': progress.get('completion'),
                'print_time': progress.get('printTime'), 'time_left': progress.get('printTimeLeft'),
                'file': ((data.get('job') or {}).get('file') or {}).get('name')}

    def files(self):
        def walk(items):
            for item in items:
                if 'children' in item:
                    yield from walk(item['children'])
                elif str(item.get('path', '')).lower().endswith(GCODE):
                    yield item['path']
        return sorted(walk(self._request('/api/files/local?recursive=true').get('files', [])))

    def file(self, path):
        try:
            return self._request('/api/files/local/' + self._quote(path))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise ValueError(f'No file "{path}" in the OctoPrint library.') from exc
            raise

    def connect(self):
        self._request('/api/connection', {'command': 'connect'})

    def disconnect(self):
        try:
            self._request('/api/connection', {'command': 'disconnect'})
        except OSError:
            pass                      # it is going to lose power either way

    def start(self, path):
        self._request('/api/files/local/' + self._quote(path), {'command': 'select', 'print': True})

    def command(self, action):
        payload = {'cancel': {'command': 'cancel'}, 'pause': {'command': 'pause', 'action': 'pause'},
                   'resume': {'command': 'pause', 'action': 'resume'}}[action]
        self._request('/api/job', payload)

    def upload(self, name, body):
        name = os.path.basename(name.replace('\\', '/')).replace('"', '')
        if not name.lower().endswith(GCODE):
            raise ValueError('Only .gcode files can be queued. Slice the model first.')
        boundary = uuid.uuid4().hex
        data = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                'Content-Type: application/octet-stream\r\n\r\n').encode() + body + f'\r\n--{boundary}--\r\n'.encode()
        result = self._request('/api/files/local', data=data, content_type=f'multipart/form-data; boundary={boundary}')
        return result['files']['local']['path']


class Klippy:
    """Klipper's own API socket. It answers even when the MCU is gone, which OctoPrint cannot."""

    def __init__(self, path):
        self.path = path

    def _call(self, method, params=None, timeout=5):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(self.path)
            sock.sendall(json.dumps({'id': 1, 'method': method, 'params': params or {}}).encode() + b'\x03')
            buffer = b''
            while b'\x03' not in buffer:
                chunk = sock.recv(65536)
                if not chunk:
                    raise OSError('Klipper closed the connection')
                buffer += chunk
        reply = json.loads(buffer.split(b'\x03')[0])
        if 'error' in reply:
            raise OSError(reply['error'].get('message', 'Klipper error'))
        return reply.get('result', {})

    def state(self):
        try:
            return self._call('info').get('state')
        except (OSError, ValueError):
            return None

    def temps(self):
        try:
            if self.state() != 'ready':
                return None
            status = self._call('objects/query', {'objects': {
                'extruder': ['temperature', 'target'], 'heater_bed': ['temperature', 'target'], 'toolhead': ['homed_axes']}})['status']
            hotend, bed = status['extruder'], status['heater_bed']
            return {'hotend': hotend['temperature'], 'bed': bed['temperature'],
                    'hotend_target': hotend['target'], 'bed_target': bed['target'],
                    'heating': bool(hotend['target'] or bed['target']), 'homed': status['toolhead']['homed_axes']}
        except (OSError, ValueError, KeyError):
            return None

    def restart(self):
        try:
            self._call('gcode/firmware_restart')
        except (OSError, ValueError):
            pass

    def gcode(self, script):
        self._call('gcode/script', {'script': script}, timeout=1800)     # Z moves at only 5 mm/s


class Plug:
    """LSC / Tuya plug over the local network. Without PLUG_* settings every method says "unknown"."""

    def __init__(self, device_id, ip, key, version=3.5):
        self.device = None
        if device_id and ip and key:
            import tinytuya
            self.device = tinytuya.OutletDevice(device_id, ip, key, version=version)
            self.device.set_socketTimeout(3)

    dps = {}

    def is_on(self):
        if not self.device:
            return None
        reply = self.device.status() or {}
        self.dps = reply.get('dps') or {}
        value = self.dps.get('1')
        return value if isinstance(value, bool) else None

    def watts(self):
        value = self.dps.get('19')              # tenths of a watt, filled by is_on()
        return value / 10 if isinstance(value, int) else None

    def set(self, on):
        if not self.device:
            return False
        reply = self.device.set_status(on, 1) or {}
        return 'Error' not in reply


# ------------------------------------------------------------------ slicing

def refresh_worker(planner, wake):
    """Prices and the sun forecast, hourly, and at once after the settings change."""
    while True:
        wake.wait(3600)
        wake.clear()
        planner.refresh()


def slicing_worker(runner, lock, jobs, models):
    """One model at a time: slicing is heavy and Klipper shares this computer."""
    while True:
        item_id = jobs.get()
        try:
            with lock:
                item = runner.find(item_id)
            if not item:
                continue
            model = next(models.glob(item_id + '.*'))
            with tempfile.TemporaryDirectory() as work:
                gcode = slicer.slice_model(model, item['options'], work)
                stats = slicer.stats(gcode)
                stem = Path(item['path']).stem[:60]
                name = f"{stem}_{item['options']['quality']}_{item_id[:4]}.gcode"
                path = runner.octo.upload(name, gcode.read_bytes())
            with lock:
                runner.sliced(item_id, path, stats)
        except Exception as exc:
            print(f'Slicing {item_id} failed: {exc}', flush=True)
            with lock:
                runner.sliced(item_id, error=str(exc)[:300])
        finally:
            for leftover in models.glob(item_id + '.*'):
                leftover.unlink()


# ------------------------------------------------------------------ web

def serve(runner, port=8000, config=None):
    lock = threading.Lock()
    config = config or runner.path.parent / 'settings.json'
    values = [settings.load(config)]
    wake = threading.Event()
    if runner.planner:
        runner.planner.settings = lambda: values[0]
        runner.planner.refresh()
        threading.Thread(target=refresh_worker, args=(runner.planner, wake), daemon=True).start()
    pages = {path: (Path(__file__).parent / name).read_bytes()
             for path, name in (('/', 'index.html'), ('/settings', 'settings.html'))}
    models = runner.path.parent / 'models'
    models.mkdir(exist_ok=True)
    jobs = queue.Queue()
    for item in runner.data['items']:       # sliced again after a restart
        if item['status'] == 'slicing':
            jobs.put(item['id'])

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, kind='application/json'):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            try:
                if self.path in pages:
                    return self._send(200, pages[self.path], 'text/html; charset=utf-8')
                if self.path == '/api/settings':
                    return self._send(200, values[0])
                with lock:
                    if self.path == '/api/state':
                        return self._send(200, runner.status())
                    if self.path == '/api/files':
                        return self._send(200, {'files': runner.octo.files()})
                self._send(404, {'error': 'Not found'})
            except Exception as exc:
                self._send(502, {'error': str(exc)})

        def _upload(self, query, length):
            name = os.path.basename(query.get('name', '').replace('\\', '/'))
            suffix = Path(name).suffix.lower()
            now = query.get('now') in ('1', 'true', 'on')
            if suffix in GCODE:
                body = self.rfile.read(length)
                with lock:
                    item = runner.add(runner.octo.upload(name, body), now)
                    item.update(slicer.stats_from(body[-100_000:]))
                    runner.save()
                    return item
            if suffix not in slicer.MODELS:
                raise ValueError('Upload an STL, 3MF, OBJ or G-code file.')
            chosen = slicer.options(query, values[0]['filaments'])
            part = models / (uuid.uuid4().hex + '.part')
            with open(part, 'wb') as handle:
                remaining = length
                while remaining:
                    chunk = self.rfile.read(min(remaining, 1 << 20))
                    if not chunk:
                        part.unlink()
                        raise ValueError('The upload was interrupted.')
                    handle.write(chunk)
                    remaining -= len(chunk)
            with lock:
                item = runner.add_model(name, chosen, now)
                shutil.move(part, models / (item['id'] + suffix))
            jobs.put(item['id'])
            return item

        def do_POST(self):
            # A custom header forces a CORS preflight, so other websites cannot drive the printer.
            if self.headers.get('X-Printq') != '1':
                return self._send(403, {'error': 'Missing X-Printq header'})
            url = urllib.parse.urlsplit(self.path)
            try:
                length = int(self.headers.get('Content-Length') or 0)
                if not 0 <= length <= 200_000_000:
                    raise ValueError('File too large.')
                if url.path == '/api/upload':
                    return self._send(200, self._upload(dict(urllib.parse.parse_qsl(url.query)), length))
                args = json.loads(self.rfile.read(length) or b'{}')
                with lock:
                    if url.path == '/api/add':
                        return self._send(200, runner.add(args.get('path'), args.get('now') is True))
                    if url.path == '/api/settings':
                        values[0] = settings.merge(values[0], args)
                        settings.save(config, values[0])
                        runner.replan()
                        wake.set()
                        return self._send(200, values[0])
                    if url.path == '/api/remove':
                        runner.remove(args.get('id'))
                    elif url.path == '/api/start-now':
                        runner.start_now(args.get('id'))
                    elif url.path == '/api/bed-clear':
                        runner.bed_clear()
                    elif url.path == '/api/job' and args.get('action') in ('pause', 'resume', 'cancel'):
                        runner.octo.command(args['action'])
                    elif url.path == '/api/power' and isinstance(args.get('on'), bool):
                        runner.power(args['on'])
                    else:
                        return self._send(404, {'error': 'Not found'})
                    self._send(200, {'ok': True})
            except ValueError as exc:
                self._send(400, {'error': str(exc)})
            except Exception as exc:
                self._send(502, {'error': str(exc)})

    def loop():
        while True:
            try:
                with lock:
                    runner.tick()
            except Exception as exc:
                runner.message = f'Error: {exc}'
                print(runner.message, flush=True)
            time.sleep(5)

    threading.Thread(target=slicing_worker, args=(runner, lock, jobs, models), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()
    ThreadingHTTPServer(('0.0.0.0', port), Handler).serve_forever()     # published on 127.0.0.1 only (compose.yml)


if __name__ == '__main__':
    env = os.environ.get
    serve(Runner(OctoPrint(env('OCTOPRINT_URL') or 'http://octoprint:5000', env('OCTOPRINT_API_KEY', '')),
                 Klippy(env('KLIPPY_SOCKET') or '/run/klipper/klipper.sock'),
                 Plug(env('PLUG_ID'), env('PLUG_IP'), env('PLUG_KEY'), float(env('PLUG_VERSION') or 3.5)),
                 env('QUEUE_FILE') or '/data/queue.json',
                 idle_minutes=float(env('IDLE_MINUTES') or 15), auto_eject=env('AUTO_EJECT') == '1',
                 planner=energy.Planner(lambda: settings.DEFAULTS)))
