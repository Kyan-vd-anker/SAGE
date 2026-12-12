"""STL / 3MF / OBJ -> G-code with OrcaSlicer's command line, using the presets fetch_profiles.py prepared."""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

import settings
from settings import QUALITY, SUPPORTS

ORCA = os.environ.get('ORCA') or '/opt/orcaslicer/AppRun'
PROFILES = Path(os.environ.get('PROFILES') or '/app/profiles')
MODELS = ('.stl', '.3mf', '.obj')
DEFAULTS = {'quality': 'standard', 'material': 'pla', 'supports': 'none', 'plate_only': False, 'infill': 15,
            'walls': 2, 'brim': False, 'copies': 1, 'scale': 100, 'orient': False}
RANGES = {'infill': (0, 100), 'walls': (1, 8), 'copies': (1, 20), 'scale': (10, 500)}


def options(raw, filaments=settings.DEFAULTS['filaments']):
    """Validate what the web page sent; anything missing gets the settings page's default for that filament."""
    material = str(raw.get('material') or DEFAULTS['material'])
    if material not in settings.MATERIALS:
        raise ValueError(f'material must be one of {", ".join(settings.MATERIALS)}.')
    preset = filaments[material]
    result = {**DEFAULTS, **{key: value for key, value in preset.items() if key in DEFAULTS},
              'material': material, 'nozzle': preset['nozzle'], 'bed': preset['bed']}
    for key, default in DEFAULTS.items():
        value = raw.get(key)
        if value in (None, ''):
            continue
        if isinstance(default, bool):
            result[key] = str(value).lower() in ('1', 'true', 'on')
        elif isinstance(default, int):
            low, high = RANGES[key]
            result[key] = int(value)
            if not low <= result[key] <= high:
                raise ValueError(f'{key} must be between {low} and {high}.')
        else:
            result[key] = str(value)
    for key, allowed in (('quality', QUALITY), ('supports', SUPPORTS)):
        if result[key] not in allowed:
            raise ValueError(f'{key} must be one of {", ".join(allowed)}.')
    return result


def process_overrides(chosen):
    supports = chosen['supports']
    return {
        'enable_support': '0' if supports == 'none' else '1',
        'support_type': 'tree(auto)' if supports == 'tree' else 'normal(auto)',
        'support_on_build_plate_only': '1' if chosen['plate_only'] else '0',
        'sparse_infill_density': f"{chosen['infill']}%",
        'wall_loops': str(chosen['walls']),
        'brim_type': 'outer_only' if chosen['brim'] else 'no_brim',
        'skirt_loops': '0',          # the start macro draws its own purge line
    }


def filament_overrides(chosen):
    """Temperatures from the settings page. Orca reads the bed from the key of the plate type, so set them all."""
    result = {}
    if 'nozzle' in chosen:
        for key in ('nozzle_temperature', 'nozzle_temperature_initial_layer'):
            result[key] = [str(chosen['nozzle'])]
        for plate in ('cool', 'eng', 'hot', 'textured', 'textured_cool', 'supertack'):
            result[f'{plate}_plate_temp'] = result[f'{plate}_plate_temp_initial_layer'] = [str(chosen['bed'])]
    return result


def stats(gcode_path):
    """Print time and filament weight from OrcaSlicer's comments (at the end of the file)."""
    with open(gcode_path, 'rb') as handle:
        handle.seek(max(0, os.path.getsize(gcode_path) - 100_000))
        return stats_from(handle.read())


def stats_from(data):
    tail = data.decode('utf-8', 'replace')
    found = {}
    time = re.search(r'estimated printing time \(normal mode\) = (.+)', tail)
    if time:
        units = {'d': 86400, 'h': 3600, 'm': 60, 's': 1}
        found['seconds'] = sum(int(n) * units[u] for n, u in re.findall(r'(\d+)([dhms])', time.group(1)))
    grams = re.search(r'total filament used \[g\] = ([\d.]+)', tail)
    if grams:
        found['grams'] = float(grams.group(1))
    return found


def slice_model(model, chosen, workdir):
    """Returns the path of the G-code. Raises ValueError with the slicer's own explanation."""
    workdir = Path(workdir)
    preset = json.loads((PROFILES / f"quality-{chosen['quality']}.json").read_text())
    preset.update(process_overrides(chosen))
    process = workdir / 'process.json'
    process.write_text(json.dumps(preset))
    filament = json.loads((PROFILES / f"material-{chosen['material']}.json").read_text())
    filament.update(filament_overrides(chosen))
    material = workdir / 'filament.json'
    material.write_text(json.dumps(filament))
    out = workdir / 'out'
    out.mkdir()
    command = [ORCA, '--datadir', str(workdir / 'data'),
               '--load-settings', f"{PROFILES / 'machine.json'};{process}",
               '--load-filaments', str(material),
               '--arrange', '1', '--orient', '1' if chosen['orient'] else '0',
               '--scale', str(chosen['scale'] / 100), '--clone-objects', str(chosen['copies']),
               '--slice', '0', '--outputdir', str(out), str(model)]
    with tempfile.TemporaryFile() as log:       # OrcaSlicer is chatty
        try:
            subprocess.run(['nice', '-n', '10', *command], stdout=log, stderr=log, timeout=1800, cwd=workdir)
        except subprocess.TimeoutExpired:
            raise ValueError('Slicing took more than 30 minutes and was stopped.')
    plates = sorted(out.glob('*.gcode'))
    try:
        result = json.loads((out / 'result.json').read_text())
    except (OSError, ValueError):
        result = {'return_code': 1, 'error_string': 'The slicer stopped without a result (out of memory?).'}
    if result.get('return_code') or not plates:
        raise ValueError(result.get('error_string') or 'Slicing failed.')
    if len(plates) > 1:
        raise ValueError('That many copies do not fit on one plate.')
    return plates[0]
