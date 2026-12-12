"""What the settings page edits, kept in /data/settings.json: filament defaults and when to print."""
import copy
import json
from pathlib import Path

MATERIALS = ('pla', 'petg', 'tpu')
QUALITY = ('fine', 'optimal', 'standard', 'draft')      # 0.12, 0.16, 0.20, 0.24 mm
SUPPORTS = ('none', 'normal', 'tree')

_FILAMENT = {'quality': 'standard', 'infill': 15, 'walls': 2, 'supports': 'none', 'brim': False}
DEFAULTS = {
    'filaments': {
        'pla': {**_FILAMENT, 'nozzle': 210, 'bed': 60},
        'petg': {**_FILAMENT, 'nozzle': 240, 'bed': 70},
        'tpu': {**_FILAMENT, 'nozzle': 225, 'bed': 45},
    },
    'energy': {
        'latitude': 52.1, 'longitude': 5.1,     # the middle of the Netherlands
        'panel_kwp': 3.0,
        'house_watts': 300,                     # what the house uses anyway, taken from the sun first
        'printer_watts': 120,
        'max_wait_hours': 24,
        'start_from': 7, 'start_until': 22,     # no unattended starts at night unless you widen this
    },
}
# The upper limits of nozzle and bed are the ones in printer.cfg: beyond them Klipper shuts down mid-print.
RANGES = {
    'nozzle': (170, 260), 'bed': (0, 100), 'infill': (0, 100), 'walls': (1, 8),
    'latitude': (50.0, 54.0), 'longitude': (3.0, 8.0), 'panel_kwp': (0.0, 100.0), 'house_watts': (0, 20000),
    'printer_watts': (20, 1000), 'max_wait_hours': (0, 72), 'start_from': (0, 23), 'start_until': (1, 24),
}
CHOICES = {'quality': QUALITY, 'supports': SUPPORTS}


def _value(key, value, default):
    if isinstance(default, bool):
        return str(value).lower() in ('1', 'true', 'on')
    if key in CHOICES:
        if value not in CHOICES[key]:
            raise ValueError(f'{key} must be one of {", ".join(CHOICES[key])}.')
        return value
    low, high = RANGES[key]
    try:
        number = float(value) if isinstance(default, float) else int(float(value))
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f'{key} must be a number.')
    if not low <= number <= high:
        raise ValueError(f'{key} must be between {low} and {high}.')
    return number


def merge(current, changes):
    """current with the given changes, every value checked. Unknown names are ignored."""
    result = copy.deepcopy(current)
    for name, filament in result['filaments'].items():
        for key, value in ((changes.get('filaments') or {}).get(name) or {}).items():
            if key in filament:
                filament[key] = _value(key, value, DEFAULTS['filaments'][name][key])
    energy = result['energy']
    for key, value in (changes.get('energy') or {}).items():
        if key in energy:
            energy[key] = _value(key, value, DEFAULTS['energy'][key])
    if energy['start_from'] >= energy['start_until']:
        raise ValueError('"Start from" must be earlier than "start until".')
    return result


def load(path):
    try:
        return merge(DEFAULTS, json.loads(Path(path).read_text()))
    except FileNotFoundError:
        return copy.deepcopy(DEFAULTS)


def save(path, values):
    tmp = Path(path).with_suffix('.tmp')
    tmp.write_text(json.dumps(values, indent=1))
    tmp.replace(path)
