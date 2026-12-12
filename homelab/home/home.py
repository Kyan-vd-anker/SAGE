"""The front door of the homelab: one page linking every service, showing which ones answer."""
import json
import os
import shutil
import socket
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent


def load(lan):
    return json.loads((HERE / 'services.json').read_text().replace('{lan}', lan))


def answers(address):
    host, port = address.rsplit(':', 1)
    try:
        with socket.create_connection((host, int(port)), timeout=1):
            return True
    except OSError:
        return False


def machine():
    """Memory and disk of the computer, in GB. /proc/meminfo is the host's even inside a container."""
    result = {}
    try:
        mem = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
        total, free = (int(mem[key].split()[0]) / 1024 ** 2 for key in ('MemTotal', 'MemAvailable'))
        result['memory'] = {'used': round(total - free, 1), 'total': round(total, 1)}
    except (OSError, KeyError):
        pass
    disk = shutil.disk_usage('/')
    result['disk'] = {'used': round(disk.used / 1024 ** 3), 'total': round(disk.total / 1024 ** 3)}
    return result


def status(services):
    with ThreadPoolExecutor(16) as pool:
        up = list(pool.map(lambda s: answers(s['check']), services))
    return {'services': [{**s, 'up': ok} for s, ok in zip(services, up)], **machine()}


def serve(port):
    services = load(os.environ.get('LAN_IP') or '127.0.0.1')
    page = (HERE / 'index.html').read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == '/':
                body, kind = page, 'text/html; charset=utf-8'
            elif self.path == '/api/status':
                body, kind = json.dumps(status(services)).encode(), 'application/json'
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()


if __name__ == '__main__':
    serve(int(os.environ.get('PORT') or 5090))
