"""Screen module: Sage puts something on one monitor of the user's laptop and takes it away again.
Holds one 'current item'; the laptop helper (screen/sage_screen.py) long-polls it and opens a fullscreen window, and
sage/static/screen.html draws it. Plugs in through register(api) at the bottom."""
import base64
import hmac
import json
import struct
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from sage import config

MAX_ITEM_BYTES = 6_000_000
_cond = threading.Condition()
_state = {'seq': int(time.time()), 'item': None, 'last_poll': 0.0}      # seq starts from the clock so a restart never repeats a seq a client already saw
_geocoded = {}


def token_ok(value):
    expected = str(config.SCREEN_TOKEN or '')
    return bool(expected) and hmac.compare_digest(str(value or '').encode('utf-8'), expected.encode('utf-8'))


def show(item):
    item = dict(item, expires=time.time() + max(10, config.SCREEN_SECONDS))
    with _cond:
        _state['seq'] += 1
        _state['item'] = item
        _cond.notify_all()
        return _state['seq']


def close():
    with _cond:
        _state['seq'] += 1
        _state['item'] = None
        _cond.notify_all()
        return _state['seq']


def poll(since, wait=0.0):
    """Returns at once when the seq differs from `since`, otherwise waits up to `wait` seconds for a change or an expiry."""
    deadline = time.time() + max(0.0, wait)
    _state['last_poll'] = time.time()
    with _cond:
        while True:
            item = _state['item']
            if item and time.time() > item['expires']:
                _state['seq'] += 1
                _state['item'] = None
            if _state['seq'] != since:
                break
            left = deadline - time.time()
            if left <= 0:
                break
            _cond.wait(min(left, 1.0))
        _state['last_poll'] = time.time()
        item = _state['item']
        return {'seq': _state['seq'], 'item': None if item is None else {k: v for k, v in item.items() if k != 'expires'}}


def dismiss(seq):
    with _cond:
        if seq != _state['seq']:
            return False
        _state['seq'] += 1
        _state['item'] = None
        _cond.notify_all()
        return True


# ---------------------------------------------------------------- content

def _text(value, limit):
    return str(value or '').strip()[:limit]


def mesh_triangles(path, limit=20000):
    """Flat x,y,z list (9 floats per triangle) of a binary or ASCII STL, decimated to `limit` triangles, in the unit box."""
    raw = Path(path).read_bytes()
    points = []
    if len(raw) >= 84 and 84 + struct.unpack('<I', raw[80:84])[0] * 50 <= len(raw) and not raw[:5].lower() == b'solid':
        count = struct.unpack('<I', raw[80:84])[0]
        step = max(1, -(-count // limit))
        for i in range(0, count, step):
            values = struct.unpack('<12f', raw[84 + i * 50:84 + i * 50 + 48])
            points.extend(values[3:])
    else:
        vertices = []
        for line in raw.decode('utf-8', 'replace').splitlines():
            parts = line.split()
            if len(parts) == 4 and parts[0].lower() == 'vertex':
                try:
                    vertices.append(tuple(float(p) for p in parts[1:]))
                except ValueError:
                    vertices.append(None)      # keeps the triangles aligned; the facet is dropped below
        count = len(vertices) // 3
        step = max(1, -(-count // limit))
        for i in range(0, count, step):
            facet = vertices[i * 3:i * 3 + 3]
            if None not in facet:
                points.extend(v for vertex in facet for v in vertex)
    if not points or any(v != v or v in (float('inf'), float('-inf')) for v in points):
        raise ValueError('The 3D model has no readable mesh.')
    low = [min(points[a::3]) for a in range(3)]
    high = [max(points[a::3]) for a in range(3)]
    size = max(h - l for h, l in zip(high, low)) or 1.0
    middle = [(h + l) / 2 for h, l in zip(high, low)]
    return [round((points[i] - middle[i % 3]) / size + 0.5, 4) for i in range(len(points))]      # centred on the middle of its box


def _geocode(place):
    url = 'https://nominatim.openstreetmap.org/search?format=json&limit=1&q=' + urllib.parse.quote(place)
    request = urllib.request.Request(url, headers={'User-Agent': 'Sage'})
    with urllib.request.urlopen(request, timeout=10) as response:
        found = json.loads(response.read(200_000))
    if not found:
        raise ValueError(f'Could not find "{place}" on the map.')
    return float(found[0]['lat']), float(found[0]['lon'])


def _build_map(args):
    label = _text(args.get('place') or args.get('title'), 120)
    if args.get('lat') is not None and args.get('lon') is not None:
        lat, lon = float(args['lat']), float(args['lon'])
    elif label:
        if label.lower() not in _geocoded:
            _geocoded[label.lower()] = _geocode(label)
        lat, lon = _geocoded[label.lower()]
    else:
        raise ValueError('A map needs a place or lat and lon.')
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError('That position is not on Earth.')
    return {'title': label or f'{lat:.4f}, {lon:.4f}', 'data': {'lat': lat, 'lon': lon, 'label': label, 'zoom': int(args.get('zoom') or 13)}}


def _version_id(module, design_id, version_id):
    if version_id:
        return int(version_id)
    versions = module._design(int(design_id))['versions']
    if not versions:
        raise ValueError('That design has no versions yet.')
    return versions[0]['id']


def _mesh(module, version_id):
    path = module.mesh_path(version_id)
    if not path:
        return None
    try:
        return mesh_triangles(path)
    except (OSError, struct.error, ValueError):
        return None


def _build_model(args):
    from sage import openscad
    vid = _version_id(openscad, args.get('design_id'), args.get('version_id'))
    triangles = _mesh(openscad, vid)
    if triangles is None:
        raise ValueError('The 3D model has no readable mesh.')
    return {'title': _text(args.get('title'), 120) or openscad._design(openscad._version(vid)['design_id'])['title'], 'data': {'triangles': triangles}}


def _build_schematic(args):
    from sage import schematic
    vid = _version_id(schematic, args.get('design_id'), args.get('version_id'))
    version = schematic._version(vid)
    return {'title': _text(args.get('title'), 120) or schematic._design(version['design_id'])['title'], 'data': {'svg': version['svg']}}


def _build_prototype(args):
    from sage import prototype
    vid = _version_id(prototype, args.get('design_id'), args.get('version_id'))
    version = prototype._version(vid)
    plan = version['plan']
    data = {'summary': _text(plan.get('summary'), 600),
            'components': [{'ref': _text(c.get('ref'), 12), 'name': _text(c.get('name'), 80), 'role': _text(c.get('role'), 80)}
                           for c in (plan.get('components') or [])[:30] if isinstance(c, dict)]}
    if version.get('schematic_svg'):
        data['svg'] = version['schematic_svg']
    triangles = _mesh(prototype, vid)
    if triangles:
        data['triangles'] = triangles
    return {'title': _text(args.get('title'), 120) or prototype._design(version['design_id'])['title'], 'data': data}


def _build_search(args):
    items = []
    for item in (args.get('items') or [])[:12]:
        if not isinstance(item, dict):
            continue
        url = _text(item.get('url'), 300)
        if url and not url.lower().startswith(('http://', 'https://')):
            continue
        items.append({'title': _text(item.get('title'), 300), 'url': url, 'snippet': _text(item.get('snippet'), 300)})
    if not items:
        raise ValueError('There are no search results to show.')
    return {'title': _text(args.get('title'), 120) or 'Search results', 'data': {'items': items}}


def _build_image(args):
    path = Path(str(args.get('path') or '')).expanduser()
    for root in (config.WORKSPACE, config.VAULT):
        try:
            resolved = (Path(root) / path).resolve() if not path.is_absolute() else path.resolve()
            resolved.relative_to(Path(root).resolve())
            break
        except ValueError:
            continue
    else:
        raise ValueError('Only images in the workspace or vault can be shown.')
    kinds = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp'}
    mime = kinds.get(resolved.suffix.lower())
    if not mime or not resolved.is_file() or resolved.stat().st_size > 4_000_000:
        raise ValueError('That image is missing, not a picture, or larger than 4 MB.')
    return {'title': _text(args.get('title'), 120) or resolved.name,
            'data': {'src': f'data:{mime};base64,' + base64.b64encode(resolved.read_bytes()).decode('ascii')}}


def _build_text(args):
    text = str(args.get('text') or '').strip()
    if not text or len(text) > 4000:
        raise ValueError('Text to show must be 1-4,000 characters.')
    return {'title': _text(args.get('title'), 120), 'data': {'text': text}}


_BUILDERS = {'map': _build_map, 'model': _build_model, 'schematic': _build_schematic, 'prototype': _build_prototype,
             'search': _build_search, 'image': _build_image, 'text': _build_text}


def build_item(kind, args):
    builder = _BUILDERS.get(str(kind))
    if not builder:
        raise ValueError('Show one of: ' + ', '.join(_BUILDERS) + '.')
    item = builder(args or {})
    item['kind'] = kind
    if len(json.dumps(item)) > MAX_ITEM_BYTES:
        raise ValueError('That is too large to show.')
    return item


# ---------------------------------------------------------------- tools and routes

def _show_tool(args):
    if not config.SCREEN_TOKEN:
        return 'The screen is not set up (SAGE_SCREEN_TOKEN is not set).'
    try:
        item = build_item(args.get('kind'), args)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        return f'I could not show that: {exc}'
    show(item)
    if time.time() - _state['last_poll'] > 60:
        return (f'I queued the {item["kind"]}, but the laptop helper has not checked in for a while (laptop off or the helper not running), '
                'so nothing may appear yet.')
    return f'Showing {item["kind"]} on the screen. It stays for {max(10, config.SCREEN_SECONDS) // 60 or 1} min or until closed.'


def _close_tool(args):
    close()
    return 'The screen is cleared.'


def _check(token):
    if not token_ok(token):
        raise PermissionError('Screen token is missing or wrong.')


def _poll_route(q):
    _check(q('token'))
    return poll(int(q('since', '-1') or -1), min(25.0, float(q('wait', '0') or 0)))


def _dismiss_route(body):
    _check(body.get('token'))
    try:
        seq = int(body.get('seq'))
    except (TypeError, ValueError):
        raise ValueError('seq must be a number')
    return {'closed': dismiss(seq)}


def register(api):
    api.tool('show_on_screen',
             'Put something on the user\'s laptop monitor, fullscreen: a map (place or lat/lon), a 3D model (3D modeller design_id), a schematic (design_id), '
             'a prototype (design_id), web search results (items with title/url/snippet), an image file in the workspace, or short text. Use it when '
             'seeing it genuinely helps (results the user is waiting for, a sketch, a map, the prototype just made) or when asked; never for small talk.',
             {"type": "object", "properties": {
                 "kind": {"type": "string", "enum": sorted(_BUILDERS)}, "title": {"type": "string"}, "place": {"type": "string"},
                 "lat": {"type": "number"}, "lon": {"type": "number"}, "zoom": {"type": "integer"},
                 "design_id": {"type": "integer"}, "version_id": {"type": "integer"},
                 "items": {"type": "array", "items": {"type": "object", "properties": {"title": {"type": "string"}, "url": {"type": "string"}, "snippet": {"type": "string"}}}},
                 "path": {"type": "string"}, "text": {"type": "string"}}, "required": ["kind"]},
             _show_tool,
             keywords=('show me', 'on the screen', 'on the monitor', 'put it on', 'show on screen', 'display it', 'show it to me'))
    api.tool('close_screen', 'Clear whatever Sage put on the laptop monitor.', {"type": "object", "properties": {}}, _close_tool,
             keywords=('close the screen', 'clear the screen', 'remove it from the screen'))
    api.route('GET', '/api/screen/poll', _poll_route)
    api.route('POST', '/api/screen/dismiss', _dismiss_route)
