"""Sage screen helper for the Windows laptop.

Asks Sage (long-poll) whether it wants to show something and, when it does, opens a fullscreen browser window on the
chosen monitor; closes only that window when Sage clears the screen, replaces it, or the window is closed.
Standard library only. Config: sage-screen.conf next to this file (JSON: server, token, monitor)."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONF = HERE / 'sage-screen.conf'
LOG = HERE / 'sage-screen.log'


def log(text):
    try:
        with LOG.open('a', encoding='utf-8') as handle:
            handle.write(time.strftime('%Y-%m-%d %H:%M:%S ') + text + '\n')
    except OSError:
        pass


def pick_monitor(monitors, setting='auto'):
    """monitor = {'x','y','w','h','primary','name'}. auto = first non-primary, else the primary one."""
    if not monitors:
        raise RuntimeError('No monitors found.')
    setting = str(setting or 'auto').strip()
    if setting.isdigit() and 1 <= int(setting) <= len(monitors):
        return monitors[int(setting) - 1]
    if setting and setting.lower() != 'auto':
        for monitor in monitors:
            if setting.lower() in str(monitor.get('name', '')).lower():
                return monitor
    for monitor in monitors:
        if not monitor.get('primary'):
            return monitor
    return monitors[0]


def browser_exe():
    for root in (os.environ.get('ProgramFiles(x86)'), os.environ.get('ProgramFiles'), os.environ.get('LocalAppData')):
        for rel in (r'Microsoft\Edge\Application\msedge.exe', r'Google\Chrome\Application\chrome.exe'):
            if root and (Path(root) / rel).is_file():
                return str(Path(root) / rel)
    raise RuntimeError('Neither Edge nor Chrome was found.')


def browser_command(url, monitor, profile_dir, exe='msedge.exe'):
    return [exe, f'--app={url}', f'--user-data-dir={profile_dir}', f'--window-position={monitor["x"]},{monitor["y"]}',
            f'--window-size={monitor["w"]},{monitor["h"]}', '--kiosk', '--edge-kiosk-type=fullscreen', '--no-first-run', '--disable-extensions']


def list_monitors():
    import ctypes
    from ctypes import wintypes

    try:      # real pixel coordinates, the same ones the browser uses to place its window
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()

    class Info(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT), ('rcWork', wintypes.RECT),
                    ('dwFlags', wintypes.DWORD), ('szDevice', wintypes.WCHAR * 32)]
    found = []
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def callback(handle, _dc, _rect, _data):
        info = Info()
        info.cbSize = ctypes.sizeof(Info)
        ctypes.windll.user32.GetMonitorInfoW(handle, ctypes.byref(info))
        r = info.rcMonitor
        found.append({'x': r.left, 'y': r.top, 'w': r.right - r.left, 'h': r.bottom - r.top,
                      'primary': bool(info.dwFlags & 1), 'name': info.szDevice})
        return 1
    ctypes.windll.user32.EnumDisplayMonitors(None, None, callback_type(callback), 0)
    return found


def read_conf():
    conf = json.loads(CONF.read_text(encoding='utf-8'))
    server = str(conf['server']).rstrip('/')
    if not server.startswith(('http://', 'https://')) or not conf.get('token'):
        raise RuntimeError('sage-screen.conf needs "server" (http://...) and "token".')
    return server, str(conf['token']), str(conf.get('monitor', 'auto'))


def stop(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            process.kill()


def main():
    server, token, setting = read_conf()
    profile = os.path.join(tempfile.gettempdir(), 'sage-screen-profile')
    process, seq = None, -1
    log('started')
    while True:
        try:
            url = f'{server}/api/screen/poll?token={urllib.parse.quote(token)}&since={seq}&wait=20'
            with urllib.request.urlopen(url, timeout=40) as response:
                data = json.loads(response.read())
        except (urllib.error.URLError, OSError, ValueError) as exc:
            log(f'poll failed: {exc}')
            time.sleep(5)
            continue
        if process and process.poll() is not None:      # the user closed the window
            process = None
        if data['seq'] == seq:
            continue
        seq = data['seq']
        if data['item'] is None:
            stop(process)
            process = None
        elif process is None:       # a window that is already open redraws itself when the item changes
            try:
                monitor = pick_monitor(list_monitors(), setting)
                page = f'{server}/static/screen.html#token={urllib.parse.quote(token)}'
                process = subprocess.Popen(browser_command(page, monitor, profile, browser_exe()))
                log(f'showing {data["item"]["kind"]} on {monitor["name"]}')
            except Exception as exc:       # a wrong monitor setting or a missing browser must not stop the helper
                log(f'could not open the window: {exc}')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception as exc:
        log(f'fatal: {exc}')
        raise
