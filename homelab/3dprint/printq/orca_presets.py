"""Put the printer, filament and quality presets into the browser OrcaSlicer, so it slices like the automatic slicer.

Usage: orca_presets.py <OrcaSlicer's /config folder>. Temperatures come from the settings page. Run it again after
changing them; it overwrites only the presets whose name starts with "My".
"""
import json
import sys
from pathlib import Path

import settings
import slicer

PRINTER = 'My Ender-3 V3 SE'


def presets(profiles, filaments):
    """(folder, preset) for everything the GUI needs."""
    read = lambda name: json.loads((profiles / name).read_text())
    machine = read('machine.json')
    machine.update(name=PRINTER, printer_settings_id=PRINTER, host_type='octoprint', print_host='http://octoprint:5000',
                   default_filament_profile=['My PLA'], default_print_profile='My 0.20 mm')
    yield 'machine', machine
    for material in settings.MATERIALS:
        name = f'My {material.upper()}'
        preset = read(f'material-{material}.json')
        preset.update(slicer.filament_overrides(filaments[material]))
        preset.update(name=name, filament_settings_id=[name], compatible_printers=[PRINTER])
        yield 'filament', preset
    for quality, height in zip(settings.QUALITY, ('0.12', '0.16', '0.20', '0.24')):
        name = f'My {height} mm'
        preset = read(f'quality-{quality}.json')
        preset.update(name=name, print_settings_id=name, compatible_printers=[PRINTER])
        yield 'process', preset


def main(config):
    values = settings.load('/data/settings.json')
    conf = Path(config) / '.config/OrcaSlicer/OrcaSlicer.conf'     # Orca must be stopped, or it writes it back
    if conf.exists():
        data, end = json.JSONDecoder().raw_decode(conf.read_text())
        data.setdefault('presets', {}).update(machine=PRINTER)
        # Orca remembers the filament and quality per printer here.
        others = [p for p in data.get('orca_presets', []) if p.get('machine') != PRINTER]
        data['orca_presets'] = others + [{'machine': PRINTER, 'filament': 'My PLA', 'process': 'My 0.20 mm'}]
        conf.write_text(json.dumps(data, indent=4))
    root = Path(config) / '.config/OrcaSlicer/user/default'
    for folder, preset in presets(slicer.PROFILES, values['filaments']):
        preset.update({'from': 'User', 'inherits': '', 'version': '2.5.3.0'})
        (root / folder).mkdir(parents=True, exist_ok=True)
        (root / folder / f"{preset['name']}.json").write_text(json.dumps(preset, indent=1))
        print('Wrote', preset['name'])


if __name__ == '__main__':
    main(sys.argv[1])
