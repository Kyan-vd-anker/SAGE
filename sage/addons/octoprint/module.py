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
             lambda args: start_print(args['path'], args.get('storage')),
             keywords=('print ', 'print from library', 'print the file', 'start printing', 'send to the printer'))
    api.guard('print_library_file', lambda text, args: None if explicit_print_request(text, args.get('path', '')) else REFUSAL)
    api.route('GET', '/api/printer/status', _status_route)
    api.brief_section(brief_lines)
