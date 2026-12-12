"""One-time smart plug setup (run through ../setup-plug.sh).

Runs tinytuya's wizard to fetch the plug's local key, finds the plug on the home network and writes
/data/plug.env. The wizard's own files (they hold the cloud secret) stay in a throwaway directory.
The key is saved as soon as it is known, so running again only searches; --new asks Tuya again.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PLUG_CATEGORIES = ('cz', 'pc')      # Tuya's codes for sockets and power strips
VERSIONS = (3.5, 3.4, 3.3)


def choose(devices, ask=input):
    """The one plug to control. With several, a person picks: switching the wrong thing off is not harmless."""
    plugs = [d for d in devices if d.get('category') in PLUG_CATEGORIES] or devices
    if not plugs:
        return None
    if len(plugs) == 1:
        return plugs[0]
    for number, device in enumerate(plugs, 1):
        print(f"  {number}. {device.get('name')} ({device.get('product_name', '')})")
    pick = ask('Which one is the 3D printer plug? Number: ').strip()
    return plugs[int(pick) - 1] if pick.isdigit() and 0 < int(pick) <= len(plugs) else None


def saved(text):
    """The device from an earlier run's plug.env, or None."""
    values = dict(line.split('=', 1) for line in text.splitlines() if '=' in line)
    values = {key: value[1:-1].replace(chr(92) + chr(39), chr(39)) for key, value in values.items()}
    if values.get('PLUG_ID') and values.get('PLUG_KEY'):
        return {'id': values['PLUG_ID'], 'key': values['PLUG_KEY'], 'name': 'the plug'}
    return None


def find(device, hosts, make, log=print):
    """(ip, protocol version) of the host that accepts this device's key, or None."""
    for ip in hosts:
        for version in VERSIONS:
            reply = make(device['id'], ip, device['key'], version).status()
            if isinstance(reply, dict) and '1' in (reply.get('dps') or {}):
                return ip, version
            log(f"  {ip} (protocol {version}): {(reply or {}).get('Error') or 'answered, but it is not a plug'}")
    return None


def env_file(values):
    # Single quotes: Tuya keys may contain $ and #, which compose would otherwise interpret.
    return ''.join(f"{key}='{str(value).replace(chr(39), chr(92) + chr(39))}'\n" for key, value in values.items())


def listening(ip):
    with socket.socket() as sock:
        sock.settimeout(0.6)
        return sock.connect_ex((ip, 6668)) == 0


def main():
    import tinytuya

    def make(device_id, ip, key, version):
        plug = tinytuya.OutletDevice(device_id, ip, key, version=version)
        plug.set_socketTimeout(3)
        plug.set_socketRetryLimit(1)
        return plug

    target = Path('/data/plug.env')
    device = None if '--new' in sys.argv or not target.exists() else saved(target.read_text())
    if not device:
        device = ask_tuya()
    save(target, {'PLUG_ID': device['id'], 'PLUG_KEY': device['key']})
    search(device, target, make)


def save(target, values):
    target.touch(mode=0o600)
    target.write_text(env_file(values))


def ask_tuya():
    with tempfile.TemporaryDirectory() as work:
        subprocess.run([sys.executable, '-m', 'tinytuya', 'wizard'], cwd=work)
        try:
            devices = json.loads((Path(work) / 'devices.json').read_text())
        except OSError:
            sys.exit('The wizard did not return any devices. Check the Access ID, Secret, region and the linked app account.')
    device = choose(devices)
    if not device:
        sys.exit('No plug chosen. Is it paired in the Smart Life app that is linked to your Tuya project?')
    return device


def search(device, target, make):
    lan = os.environ['LAN']
    print(f"Looking for {device.get('name')} on {lan}.x ...")
    with ThreadPoolExecutor(64) as pool:
        addresses = [f'{lan}.{n}' for n in range(1, 255)]
        hosts = [ip for ip, up in zip(addresses, pool.map(listening, addresses)) if up]
    found = find(device, hosts, make)
    if not found:
        print(f'Devices here that could be the plug: {hosts or "none"}')
        sys.exit('The key is saved, but no device here accepted it. Close the Smart Life app on your phone (the plug takes '
                 'one local connection), check it is on the same network as this PC, and run this again. No codes needed.')
    ip, version = found
    save(target, ({'PLUG_ID': device['id'], 'PLUG_IP': ip, 'PLUG_KEY': device['key'], 'PLUG_VERSION': version}))
    print(f'Done: found the plug at {ip}. Give that address a fixed reservation in your router.')


if __name__ == '__main__':
    main()
