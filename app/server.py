"""Small LAN dashboard. Run behind HTTPS on shared networks."""
import base64
import hmac
import json
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .policy import edit_view, policy
from .storage import albums, bulk_review, connect, dashboard, details, review, update_policy
from .worker import Worker

STATIC = Path(__file__).parent / 'static'
ASSETS = {'/': ('index.html', 'text/html'), '/static/app.js': ('app.js', 'text/javascript'),
          '/static/settings.js': ('settings.js', 'text/javascript'),
          '/static/settings.css': ('settings.css', 'text/css'),
          '/static/overview.js': ('overview.js', 'text/javascript'),
          '/static/overview.css': ('overview.css', 'text/css'),
          '/static/levels.js': ('levels.js', 'text/javascript'),
          '/static/levels.css': ('levels.css', 'text/css'),
          '/static/favicon.svg': ('favicon.svg', 'image/svg+xml'),
          '/static/style.css': ('style.css', 'text/css')}


def password(data):
    if os.getenv('AUDIT_PASSWORD'):
        return os.environ['AUDIT_PASSWORD']
    p = data / 'dashboard-password'
    if not p.exists():
        with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as f:
            f.write(secrets.token_urlsafe(24))
    value = p.read_text().strip()
    if not value:
        raise ValueError('Empty password file')
    return value


class Handler(BaseHTTPRequestHandler):
    def send(self, status, value, kind='application/json'):
        if kind == 'application/json':
            value = json.dumps(value, allow_nan=False).encode()
        self.send_response(status)
        if status == 401:
            self.send_header('WWW-Authenticate', 'Basic realm="Music Audit", charset="UTF-8"')
        self.send_header('Content-Type', kind+'; charset=utf-8')
        self.send_header('Content-Length', str(len(value)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(value)

    def handle_request(self):
        worker = self.server.worker
        path = self.path.partition('?')[0]
        get = self.command == 'GET'
        if get and path == '/health':
            return self.send(200, {'ok': self.server.runner.is_alive()})
        if self.server.auth is not None and not hmac.compare_digest(
                self.headers.get('Authorization', '').encode(), self.server.auth):
            return self.send(401, {'error':'Authentication required'})
        if get and path in ASSETS:
            name, kind = ASSETS[path]
            return self.send(200, (STATIC/name).read_bytes(), kind)
        if not get:
            if self.headers.get('X-Music-Audit') != '1' or self.headers.get_content_type() != 'application/json':
                return self.send(403, {'error':'Expected dashboard request'})
            length = int(self.headers.get('Content-Length',0))
            limit = 512 * 1024 if path in ('/api/bulk-review', '/api/bulk-rescan') else 32768
            if not 0 < length <= limit:
                raise ValueError('Invalid body size')
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError('Expected object')
            if path == '/api/scan':
                worker.request(body.get('full') is True)
                return self.send(202, {'ok':True})
            if path == '/api/cancel':
                worker.cancel()
                return self.send(200, {'ok':True})
            if path in ('/api/bulk-review', '/api/bulk-rescan'):
                keys = body.get('ids')
                if (not isinstance(keys, list) or not 1 <= len(keys) <= 50000
                        or any(type(key) is not int or not 0 < key < 2 ** 63 for key in keys)
                        or len(set(keys)) != len(keys)):
                    raise ValueError('Select unique album IDs')
                if path == '/api/bulk-rescan':
                    with worker.lock, connect(worker.path) as db:
                        db.execute('BEGIN IMMEDIATE')
                        for key in keys:
                            worker.enqueue(db, key)
                else:
                    with connect(worker.path) as db:
                        db.execute('BEGIN IMMEDIATE')
                        bulk_review(db, keys, body.get('status'), body.get('notes', ''))
                return self.send(200, {'ok': True, 'count': len(keys)})
            if path in ('/api/views', '/api/settings'):
                with connect(worker.path) as db:
                    db.execute('BEGIN IMMEDIATE')
                    if path == '/api/views':
                        edit_view(db, body)
                        result = {'ok': True}
                    else:
                        result = update_policy(db, body)
                return self.send(200, result)
        with connect(worker.path) as db:
            if get and path == '/api/albums':
                db.execute('BEGIN')
                settings = policy(db)
                rows = albums(db, settings)
                extra = dashboard(db, rows, settings)
                for row in rows:
                    if row['folder'] == worker.current:
                        row['job'] = 'running'
                url = os.getenv('TIDARR_URL', '').strip().rstrip('/')
                scan = worker.stats.copy()
                scan['removed'] = db.execute('SELECT count(*) FROM removed').fetchone()[0]
                scan['waiting'] = db.execute('SELECT count(*) FROM retries WHERE due>?',
                                             (time.time(),)).fetchone()[0]
                return self.send(200, dict(albums=rows, scan=scan, tidarr=url+'/search/{query}' if url else '', **extra))
            match = re.fullmatch(r'/api/albums/([0-9]{1,18})(/review|/rescan)?', path)
            if not match:
                raise KeyError(path)
            key, op = match.groups()
            if get and not op:
                return self.send(200, details(db, key))
            if not get and op == '/review':
                db.execute('BEGIN IMMEDIATE')
                review(db, key, body.get('status'), body.get('notes',''))
            elif not get and op == '/rescan':
                with worker.lock:
                    worker.enqueue(db, key)
            else:
                raise KeyError(path)
        self.send(202, {'ok':True})

    def do_GET(self):
        try:
            self.handle_request()
        except KeyError:
            self.send(404, {'error':'Unknown album or endpoint'})
        except ValueError as exc:
            self.send(400, {'error':str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            pass

    do_POST = do_GET


def build(worker, address):
    service = ThreadingHTTPServer(address, Handler)
    service.worker = worker
    service.auth = None
    if os.getenv('AUTH_ENABLED', 'true').lower() != 'false':
        service.auth = b'Basic ' + base64.b64encode(('audit:' + password(worker.data)).encode())
    service.runner = threading.Thread(target=worker.run, daemon=True)
    return service


if __name__ == '__main__':
    os.umask(0o077)
    worker = Worker(os.getenv('MUSIC_ROOT','/music'), os.getenv('DATA_ROOT','/data'))
    server = build(worker, ('0.0.0.0',8080))
    if worker.pilot() is not None:
        worker.request()
    server.runner.start()
    server.serve_forever()
