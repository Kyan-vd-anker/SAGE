"""Run at image build: fetch the Ender 3 V3 SE presets from OrcaSlicer's repository and flatten their
`inherits` chains, which the command-line slicer does not resolve itself."""
import json
import os
import sys
import urllib.parse
import urllib.request

BASE = 'https://raw.githubusercontent.com/OrcaSlicer/OrcaSlicer/v2.5.3/resources/profiles'
PRINTER = 'Creality Ender-3 V3 SE 0.4 nozzle'
WANTED = {
    'machine': ('machine', PRINTER),
    'quality-fine': ('process', '0.12mm Fine @Creality Ender3V3SE 0.4'),
    'quality-optimal': ('process', '0.16mm Optimal @Creality Ender3V3SE 0.4'),
    'quality-standard': ('process', '0.20mm Standard @Creality Ender3V3SE 0.4'),
    'quality-draft': ('process', '0.24mm Draft @Creality Ender3V3SE 0.4'),
    'material-pla': ('filament', 'CR-PLA @Ender-3 V3 SE-all'),
    'material-petg': ('filament', 'Generic PETG @Ender-3 V3 SE-all'),
    'material-tpu': ('filament', 'Generic TPU @Ender-3 V3 SE-all'),
}
# The printer runs Klipper with its own start and end macros (config/printer.cfg).
MACHINE = {
    'gcode_flavor': 'klipper',
    'machine_start_gcode': 'START_PRINT BED_TEMP=[bed_temperature_initial_layer_single] EXTRUDER_TEMP=[nozzle_temperature_initial_layer]',
    'machine_end_gcode': 'END_PRINT',
}


def get(path):
    with urllib.request.urlopen(f'{BASE}/{urllib.parse.quote(path)}', timeout=60) as response:
        return json.load(response)


def main(out):
    index = {}
    for vendor in ('OrcaFilamentLibrary', 'Creality'):     # Creality wins on equal names
        data = get(f'{vendor}.json')
        for kind in ('machine', 'process', 'filament'):
            for entry in data.get(f'{kind}_list', []):
                index[kind, entry['name']] = f"{vendor}/{entry['sub_path']}"

    def flatten(kind, name):
        own = get(index[kind, name])
        parent = own.pop('inherits', '')
        return {**(flatten(kind, parent) if parent else {}), **own}

    os.makedirs(out, exist_ok=True)
    for file, (kind, name) in WANTED.items():
        preset = flatten(kind, name)
        preset.update(MACHINE if kind == 'machine' else {})
        preset.update({'from': 'system', 'inherits': ''})
        with open(os.path.join(out, file + '.json'), 'w') as handle:
            json.dump(preset, handle, indent=1)
        print(file, len(preset))


if __name__ == '__main__':
    main(sys.argv[1])
