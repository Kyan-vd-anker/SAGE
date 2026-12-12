"""OctoPrint module: a small, bounded REST client for reading its G-code library and starting an explicitly requested file.
Plugs into Sage through register(api) at the bottom; nothing else in Sage imports this file directly."""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath

from sage import config, db

_ALLOWED_GCODE = {'.gcode', '.gco', '.gc'}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def configured():
    return bool(str(config.OCTOPRINT_URL).strip() and str(config.OCTOPRINT_API_KEY).strip())


def _base_url():
    base = str(config.OCTOPRINT_URL or '').strip().rstrip('/')
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeError('Configure SAGE_OCTOPRINT_URL as the OctoPrint http(s) base address, without a username, password, query, or fragment.')
    key = str(config.OCTOPRINT_API_KEY or '').strip()
    if not key or '\r' in key or '\n' in key:
        raise RuntimeError('OctoPrint is not configured. Set SAGE_OCTOPRINT_API_KEY in Sage’s private service environment.')
    return base, key


def _request(path, method='GET', payload=None, timeout=8):
    base, key = _base_url()
    url = base + path
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    headers = {'X-Api-Key': key, 'Accept': 'application/json'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(1_000_000)
    except urllib.error.HTTPError as exc:
        detail = ''
        try:
            detail = exc.read(600).decode('utf-8', 'replace').strip()
        except OSError:
            pass
        raise RuntimeError(f'OctoPrint returned HTTP {exc.code}' + (f': {detail}' if detail else '.')) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f'Could not reach OctoPrint: {exc}') from exc
    if not raw:
        return {}
    try:
        result = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise RuntimeError('OctoPrint returned invalid JSON.') from exc
    if not isinstance(result, dict):
        raise RuntimeError('OctoPrint returned an unexpected response.')
    return result


def _storage(value=None):
    storage = str(value or config.OCTOPRINT_STORAGE or 'local').strip().lower()
    if storage not in ('local', 'sdcard'):
        raise ValueError('Choose OctoPrint storage local or sdcard.')
    return storage


def status():
    if not configured():
        return {'configured': False, 'connected': False, 'message': 'Set SAGE_OCTOPRINT_URL and SAGE_OCTOPRINT_API_KEY to connect OctoPrint.'}
    data = _request('/api/printer')
    state = data.get('state') if isinstance(data.get('state'), dict) else {}
    flags = state.get('flags') if isinstance(state.get('flags'), dict) else {}
    temps = data.get('temperature') if isinstance(data.get('temperature'), dict) else {}
    def reading(name):
        item = temps.get(name) if isinstance(temps.get(name), dict) else {}
        return {key: item[key] for key in ('actual', 'target') if isinstance(item.get(key), (int, float))}
    return {
        'configured': True,
        'connected': True,
        'state': str(state.get('text', 'unknown'))[:80],
        'operational': bool(flags.get('operational')),
        'printing': bool(flags.get('printing')),
        'paused': bool(flags.get('paused')),
        'tool0': reading('tool0'),
        'bed': reading('bed'),
    }


def _safe_path(value):
    path = str(value or '').strip().replace('\\', '/')
    if not path or path.startswith('/') or '\x00' in path or re.match(r'^[A-Za-z]:', path):
        raise ValueError('Use a relative file path from the OctoPrint library.')
    parts = path.split('/')
    if any(part in ('', '.', '..') for part in parts):
        raise ValueError('The OctoPrint library path is invalid.')
    return '/'.join(parts)


def _walk_files(items, storage, output):
    if not isinstance(items, list):
        return
    for item in items:
        if not isinstance(item, dict):
            continue
        path = str(item.get('path') or '').strip()
        children = item.get('children')
        if isinstance(children, list):
            _walk_files(children, storage, output)
            continue
        if not path:
            continue
        try:
            path = _safe_path(path)
        except ValueError:
            continue
        name = str(item.get('name') or PurePosixPath(path).name)[:180]
        kind = str(item.get('type') or item.get('typePath') or '').lower()
        if PurePosixPath(name).suffix.lower() not in _ALLOWED_GCODE and kind != 'machinecode':
            continue
        if PurePosixPath(name).suffix.lower() not in _ALLOWED_GCODE:
            continue
        analysis = item.get('gcodeAnalysis') if isinstance(item.get('gcodeAnalysis'), dict) else {}
        size = item.get('size')
        size = int(size) if isinstance(size, (int, float)) and size >= 0 else None
        duration = analysis.get('estimatedPrintTime')
        duration = int(duration) if isinstance(duration, (int, float)) and duration >= 0 else None
        output.append({'name': name, 'path': path, 'storage': storage, 'size_bytes': size, 'estimated_seconds': duration})


def list_files(storage=None, limit=100):
    storage = _storage(storage)
    if not configured():
        raise RuntimeError('OctoPrint is not configured. See OCTOPRINT.md.')
    limit = max(1, min(200, int(limit)))
    query = urllib.parse.urlencode({'recursive': 'true'})
    result = _request(f'/api/files/{storage}?{query}')
    files = []
    _walk_files(result.get('files'), storage, files)
    files.sort(key=lambda item: item['path'].casefold())
    return {'storage': storage, 'count': len(files), 'files': files[:limit], 'truncated': len(files) > limit}


def explicit_print_request(message, path):
    text = str(message or '').strip()
    command = re.search(r"(?i)^\s*(?:(?:sage|hey sage)[,:]?\s*)?(?:please\s+)?(?:print|start\s+(?:printing|a\s+print(?:\s+of)?)|send\s+.+?\s+to\s+(?:the\s+)?printer)\b|^\s*(?:can|could)\s+you\s+(?:please\s+)?(?:print|start\s+printing)\b", text)
    if not command:
        return False
    try:
        safe = _safe_path(path)
    except ValueError:
        return False
    name = PurePosixPath(safe).name
    return bool(name and re.search(r'(?i)(?<![\w])' + re.escape(name) + r'(?![\w])', text))


def explicit_queue_request(message, path):
    """A direct print command, or "queue X" / "add X to the queue", naming the file."""
    text = str(message or '').strip()
    if explicit_print_request(text, path):
        return True
    lead = r'(?i)^\s*(?:(?:hey\s+)?sage[,:]?\s*)?(?:(?:can|could)\s+you\s+)?(?:please\s+)?'
    if not re.search(lead + r'(?:queue\b|add\b.+\bqueue\b)', text):
        return False
    try:
        name = PurePosixPath(_safe_path(path)).name
    except ValueError:
        return False
    return bool(re.search(r'(?i)(?<![\w])' + re.escape(name) + r'(?![\w])', text))


def start_print(path, storage=None):
    storage = _storage(storage)
    path = _safe_path(path)
    if PurePosixPath(path).suffix.lower() not in _ALLOWED_GCODE:
        raise ValueError('Sage can start existing G-code files only. It will not slice or run STL/3MF models.')
    encoded = '/'.join(urllib.parse.quote(part, safe='') for part in path.split('/'))
    matching = _request(f'/api/files/{storage}/{encoded}')
    name = str(matching.get('name') or PurePosixPath(path).name)[:180]
    if (matching.get('type') != 'machinecode' and PurePosixPath(name).suffix.lower() not in _ALLOWED_GCODE) or PurePosixPath(name).suffix.lower() not in _ALLOWED_GCODE:
        raise ValueError('That exact path is not an existing G-code file in the selected OctoPrint library. List the library and choose an existing G-code file.')
    analysis = matching.get('gcodeAnalysis') if isinstance(matching.get('gcodeAnalysis'), dict) else {}
    duration = analysis.get('estimatedPrintTime')
    duration = int(duration) if isinstance(duration, (int, float)) and duration >= 0 else None
    state = status()
    if not state.get('operational'):
        raise RuntimeError(f'The printer is not operational (state: {state.get("state", "unknown")}). No print was started.')
    if state.get('printing') or state.get('paused'):
        raise RuntimeError('The printer already has an active or paused job. No new print was started.')
    result = _request(f'/api/files/{storage}/{encoded}', method='POST', payload={'command': 'select', 'print': True})
    return {
        'status': 'print_command_accepted',
        'file': path,
        'storage': storage,
        'estimated_seconds': duration,
        'message': 'OctoPrint accepted the command to select and start this existing G-code file.',
        'response': result,
    }


# ------------------------------------------------------------------ the print queue (homelab/3dprint)

def _queue(path, payload=None, data=None):
    if not config.PRINTQUEUE_URL:
        raise RuntimeError('The print queue is not configured. Set SAGE_PRINTQUEUE_URL (see OCTOPRINT.md).')
    if payload is not None:
        data = json.dumps(payload).encode('utf-8')
    request = urllib.request.Request(config.PRINTQUEUE_URL + path, data=data, headers={'X-Printq': '1'})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=20) as response:
            return json.loads(response.read(1_000_000))
    except urllib.error.HTTPError as exc:
        raise RuntimeError('Print queue: ' + exc.read(600).decode('utf-8', 'replace')) from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise RuntimeError(f'Could not reach the print queue: {exc}') from exc


def queue_add(path, now=False):
    path = _safe_path(path)
    item = _queue('/api/add', {'path': path, 'now': now})
    state = _queue('/api/state')
    return {'status': 'queued', 'file': path, 'id': item.get('id'), 'waiting_for': state.get('hold'),
            'message': 'Added to the print queue. It starts on its own once the printer is free and the bed is clear'
                       + ('.' if now else ', when power is cheap or the sun shines.')}


def print_file(path, storage=None):
    """With a queue, "print X" goes through it: that powers the printer on and respects a part still on the bed."""
    if config.PRINTQUEUE_URL and _storage(storage) == 'local':
        return queue_add(path, now=True)      # "print X" means now; "queue X" waits for cheap power
    return start_print(path, storage)


def print_model(body):
    """The 3D modeller's Print button: send that version's STL to the print station, which slices and queues it."""
    from sage import openscad
    mesh = openscad.mesh_path(int(body.get('version_id') or 0))
    if not mesh:
        raise ValueError('This version has no STL to print. Render it first.')
    box = openscad._stl_bounds(mesh)
    size = [box[axis + 3] - box[axis] for axis in range(3)]
    if size[0] > 220 or size[1] > 220 or size[2] > 250:
        raise ValueError(f'Too big for the printer: {size[0]:.0f} x {size[1]:.0f} x {size[2]:.0f} mm (the limit is 220 x 220 x 250).')
    name = re.sub(r'[^\w.-]+', '_', str(body.get('name') or 'model'))[:60] + '.stl'
    options = {key: str(body[key]) for key in ('quality', 'material', 'supports') if body.get(key)}
    if body.get('now') is True:
        options['now'] = '1'
    try:
        _queue('/api/upload?' + urllib.parse.urlencode({'name': name, **options}), data=mesh.read_bytes())
    except RuntimeError as exc:
        raise ValueError(str(exc)) from exc
    return {'message': f'{name} is being sliced and added to the print queue. Watch it on the print station.'}


def explicit_bed_clear(message):
    text = str(message or '')
    return bool(re.search(r'(?i)\bbed\b.{0,20}\b(clear|cleared|empty)\b|\b(cleared|emptied)\b.{0,20}\bbed\b', text)
                and not re.search(r"(?i)\?|\b(not|isn't|is it|when|if)\b", text))


def explicit_power(message, on):
    word = 'on' if on else 'off'
    return bool(re.search(rf'(?i)\b(turn|switch|power)\b[^.?!]{{0,30}}\bprinter\b[^.?!]{{0,10}}\b{word}\b|\b(turn|switch|power)\s+{word}\b[^.?!]{{0,20}}\bprinter\b', str(message or '')))


# ------------------------------------------------------------------ the module hook

REFUSAL = 'I only start a printer job when you directly ask me to print a named G-code file. Ask me to list the printer library or give the exact file name.'


def _status_route(q):
    try:
        return status()
    except RuntimeError as exc:
        return {'configured': configured(), 'connected': False, 'message': str(exc)}


def brief_lines(now=None):
    """The printer part of the daily brief: what it is doing now, and any print that ended in the last 14 hours."""
    if not configured():
        return []
    lines = []
    try:
        data = _request('/api/job', timeout=3)
        state = str(data.get('state') or '')
        progress = data.get('progress') if isinstance(data.get('progress'), dict) else {}
        job = data.get('job') if isinstance(data.get('job'), dict) else {}
        file = job.get('file') if isinstance(job.get('file'), dict) else {}
        name = str(file.get('name') or file.get('display') or 'a file')[:80]
        if state.lower().startswith(('print', 'paus', 'resum')):
            text = f"3D printer: {'paused' if state.lower().startswith('paus') else 'printing'} {name}, {float(progress.get('completion') or 0):.0f}% done"
            left = progress.get('printTimeLeft')
            if isinstance(left, (int, float)) and left > 0:
                text += f', about {max(1, round(left / 60))} min left'
            lines.append(text + '.')
        elif state:
            lines.append(f'3D printer: {state.lower()}.')
    except Exception:
        return []         # unreachable printer: no line, never a broken brief
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=14)).isoformat(timespec='seconds')
    try:
        for row in db.rows("SELECT content FROM memories WHERE source='event: printer' AND created_at>=? ORDER BY id DESC LIMIT 3", (cutoff,)):
            text = str(row['content'])
            lines.append('3D printer: ' + (text[text.find('Print '):] if 'Print ' in text else text)[:160])
    except Exception:
        pass
    return lines


def register(api):
    api.tool('get_printer_status', 'Read OctoPrint printer connection, operational/printing/paused state, and available temperatures.',
             {"type": "object", "properties": {}}, lambda args: status(),
             keywords=('printer status', 'octoprint status', 'printer ready', 'printer connection', 'check the printer'))
    api.tool('list_printer_library', 'List existing G-code files in the configured OctoPrint local or SD-card library. This does not upload or slice models.',
             {"type": "object", "properties": {"storage": {"type": "string", "enum": ["local", "sdcard"]}, "limit": {"type": "integer", "minimum": 1, "maximum": 200}}},
             lambda args: list_files(args.get('storage'), args.get('limit', 100)),
             keywords=('printer library', 'printer files', 'octoprint files', 'what can i print', 'list gcode', 'g-code library'))
    api.tool('print_library_file', 'Start an existing G-code file from the OctoPrint library. Use only after the user directly commands Sage to print that named file; no upload, slicing, or model selection.',
             {"type": "object", "properties": {"path": {"type": "string"}, "storage": {"type": "string", "enum": ["local", "sdcard"]}}, "required": ["path"]},
             lambda args: print_file(args['path'], args.get('storage')),
             keywords=('print ', 'print from library', 'print the file', 'start printing', 'send to the printer'))
    api.guard('print_library_file', lambda text, args: None if explicit_print_request(text, args.get('path', '')) else REFUSAL)
    api.tool('add_to_print_queue', 'Add an existing G-code file from the OctoPrint library to the print queue; it starts when power is cheap or the sun shines. Use only when the user directly asks to queue or print that named file.',
             {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
             lambda args: queue_add(args['path']), keywords=('print queue', 'queue ', 'to the queue'))
    api.guard('add_to_print_queue', lambda text, args: None if explicit_queue_request(text, args.get('path', '')) else REFUSAL)
    api.tool('get_print_queue', 'Read the print queue: jobs, whether it is waiting for someone to clear the bed, printer power and temperatures.',
             {"type": "object", "properties": {}}, lambda args: _queue('/api/state'),
             keywords=('print queue', 'queued prints', 'what is in the queue', 'printer queue'))
    api.tool('confirm_print_bed_clear', 'Tell the print queue the bed is empty so the next job may start. Only when the user says they cleared it.',
             {"type": "object", "properties": {}}, lambda args: _queue('/api/bed-clear', {}),
             keywords=('bed is clear', 'bed clear', 'cleared the bed', 'bed is empty'))
    api.guard('confirm_print_bed_clear', lambda text, args: None if explicit_bed_clear(text) else 'Say "the bed is clear" after you have looked at it.')
    api.tool('set_printer_power', 'Turn the 3D printer on or off through its smart plug. It stays on while printing or hot.',
             {"type": "object", "properties": {"on": {"type": "boolean"}}, "required": ["on"]},
             lambda args: _queue('/api/power', {'on': args['on'] is True}),
             keywords=('printer on', 'printer off', 'turn on the printer', 'turn off the printer'))
    api.guard('set_printer_power', lambda text, args: None if explicit_power(text, args.get('on') is True) else 'I only switch the printer when you directly ask me to turn it on or off.')
    api.route('GET', '/api/printer/status', _status_route)
    api.route('POST', '/api/printer/print-model', print_model)
    api.brief_section(brief_lines)
