"""One persistent album queue, bounded track concurrency."""
import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from .policy import policy
from .storage import connect, now, record_day, record_failure, save, setup

AUDIO = {'.flac', '.mp3', '.m4a', '.opus', '.ogg', '.wav', '.aac', '.aiff', '.alac', '.ape', '.wv'}


QUIET_SECONDS = 60
MAX_RETRIES = 10


class FilesChanging(ValueError):
    """Defer this album without treating a transfer as a failed scan."""

    def __init__(self, stamp):
        super().__init__('Files changed during transfer or analysis')
        self.stamp = stamp


def files(root, folder):
    base = root / folder
    if base.resolve(strict=True) != base or not base.is_relative_to(root) or '..' in base.parts:
        raise ValueError('Invalid library path')
    return sorted(p for p in base.iterdir() if not p.name.startswith('.') and
                  p.suffix.lower() in AUDIO and not p.is_symlink() and p.is_file())


def fingerprint(paths):
    if not paths:
        raise ValueError('Album missing or empty')
    return json.dumps([(p.name, s.st_size, s.st_mtime_ns) for p in paths for s in [p.stat()]])


def snapshot(root, folder):
    try:
        paths = files(root, folder)
        return paths, fingerprint(paths) if paths else ''
    except FileNotFoundError as exc:
        # A file can disappear between enumeration and stat during a replacement.
        if root.is_dir():
            raise FilesChanging('') from exc
        raise


def fail(exc):
    raise exc


class Worker:
    def __init__(self, root, data):
        self.root = Path(root).resolve()
        self.data = Path(data).resolve()
        if self.data.is_relative_to(self.root):
            raise ValueError('Data must be outside the music library')
        self.data.mkdir(exist_ok=True, parents=True)
        self.path = self.data / 'audit.sqlite'
        setup(self.path)
        self.trend_day = now()[:10]
        self.lock = threading.RLock()
        self.stats = dict(state='idle', done=0, total=0, error='')
        self.cancelled = threading.Event()
        self.workers = max(1, min(8, int(os.getenv('WORKERS', '2'))))
        self.ml = os.getenv('ML_ENABLED', 'false').lower() == 'true'
        self.current = None

    def pilot(self):
        p = self.data / 'pilot.txt'
        if p.exists():
            return {line.strip() for line in p.read_text().splitlines() if line.strip()}
        return None

    def request(self, full=False):
        with self.lock, connect(self.path) as db:
            if self.stats['state'] == 'inventory':
                return
            self.cancelled.clear()
            db.execute("INSERT OR REPLACE INTO settings VALUES('request',?)", ('full' if full else 'delta',))

    def enqueue(self, db, key):
        row = db.execute('SELECT folder FROM albums WHERE id=?', (key,)).fetchone()
        if not row:
            raise KeyError(key)
        folder = row[0]
        allowed = self.pilot()
        if allowed is not None and folder not in allowed:
            raise ValueError('Outside pilot list')
        if folder != self.current:
            self.cancelled.clear()
            db.execute('INSERT INTO jobs VALUES(?,1) ON CONFLICT(folder) DO UPDATE SET urgent=1',
                       (folder,))

    def cancel(self):
        with self.lock, connect(self.path) as db:
            self.cancelled.set()
            db.execute('DELETE FROM jobs')
            db.execute("DELETE FROM settings WHERE key='request'")
            self.stats['state'] = 'cancelled'

    def can_archive(self, folder):
        # Verify other known folders independently of the original inventory.
        # A disconnected mount or partial tree must not empty the dashboard.
        if self.pilot() is not None:
            return False
        with connect(self.path) as db:
            active = [r[0] for r in db.execute(
                'SELECT folder FROM albums EXCEPT SELECT folder FROM removed')]
        if folder not in active:
            return False
        required = max(1, len(active) - max(1, len(active) // 10))
        present = 0
        for other in active:
            if other == folder:
                continue
            try:
                if files(self.root, other):
                    present += 1
            except FileNotFoundError:
                continue
            if present >= required:
                break
        if present < required:
            return False
        try:
            return not files(self.root, folder)
        except FileNotFoundError:
            return self.root.is_dir()

    def inventory(self, full):
        self.stats.update(state='inventory', done=0, total=0, error='')
        pilot = self.pilot()
        todo = []
        with connect(self.path) as db:
            known = dict(db.execute(
                'SELECT folder,stamp FROM albums WHERE folder NOT IN (SELECT folder FROM removed)'))
            failed = {r[0] for r in db.execute('SELECT folder FROM failures')}
        seen = set()
        if pilot is None:
            def walk():
                for base, dirs, names in os.walk(self.root, onerror=fail):
                    dirs[:] = [n for n in dirs if not n.startswith(('.', '@', '#'))]
                    if any(Path(n).suffix.lower() in AUDIO and not n.startswith('.') for n in names):
                        yield str(Path(base).relative_to(self.root))
            folders = walk()
        else:
            folders = sorted(pilot)
        for folder in folders:
            if self.cancelled.is_set():
                return
            paths = files(self.root, folder)
            if not paths:
                continue
            seen.add(folder)
            if full or folder in failed or known.get(folder) != fingerprint(paths):
                todo.append((folder,))
        if not seen:
            raise ValueError('Music mount empty or unavailable. Previous results retained.')
        missing = (set(known) if pilot is None else pilot) - seen
        if pilot is None and len(missing) <= max(1, len(known) // 10):
            todo.extend((folder,) for folder in sorted(missing))
        with self.lock, connect(self.path) as db:
            if self.cancelled.is_set():
                return
            db.executemany('INSERT OR IGNORE INTO jobs VALUES(?,0)', todo)
            self.stats.update(state='running', total=db.execute('SELECT count(*) FROM jobs').fetchone()[0],
                              error=f'{len(missing)} folders missing. Snapshots retained.' if missing and (pilot is not None or len(missing) > max(1, len(known) // 10)) else '')

    def scan(self, folder, previous=None):
        from .analyze import analyze_album
        allowed = self.pilot()
        if allowed is not None and folder not in allowed:
            raise ValueError('Outside pilot list')
        paths, before = snapshot(self.root, folder)
        if not paths or (previous is not None and previous != before) or any(
                time.time() - ns / 1e9 < QUIET_SECONDS for _, _, ns in json.loads(before)):
            raise FilesChanging(before)
        with connect(self.path) as db:
            settings = policy(db)
        tracks = analyze_album(list(map(str, paths)), self.workers, self.ml, settings)
        _, after = snapshot(self.root, folder)
        if after != before:
            raise FilesChanging(after)
        if sorted(t['path'] for t in tracks) != list(map(str, paths)):
            raise ValueError('Incomplete analyzer results')
        for t in tracks:
            t['path'] = str(Path(t['path']).relative_to(self.root))
        with self.lock, connect(self.path) as db:
            if not self.cancelled.is_set():
                db.execute('BEGIN IMMEDIATE')
                incomplete = any('error' in t['findings'] for t in tracks)
                prior = db.execute('SELECT 1 FROM albums WHERE folder=?', (folder,)).fetchone()
                if incomplete and prior and not any('integrity' in t['findings'] for t in tracks):
                    raise ValueError('Incomplete analysis. Will retry on next inventory.')
                save(db, folder, tracks, 'incomplete' if incomplete else before)

    def step(self):
        dt = datetime.now()
        today = dt.date().isoformat()
        with self.lock, connect(self.path) as db:
            day = now()[:10]
            if day != self.trend_day:
                record_day(db, self.trend_day)
                self.trend_day = day
            settings = dict(db.execute('SELECT * FROM settings'))
            target = os.getenv('SCAN_TIME', '03:00')
            if 'date' not in settings and dt.strftime('%H:%M') > target:
                db.execute("INSERT INTO settings VALUES('date',?)", (today,))
                settings['date'] = today
            if dt.strftime('%H:%M') >= target and settings.get('date') != today:
                db.execute("INSERT OR REPLACE INTO settings VALUES('date',?)", (today,))
                self.cancelled.clear()
                settings.setdefault('request', 'delta')
                db.execute("INSERT OR REPLACE INTO settings VALUES('request',?)", (settings['request'],))
            job = db.execute('''
                SELECT jobs.folder,COALESCE(attempts,0),stamp
                FROM jobs LEFT JOIN retries USING(folder)
                WHERE due IS NULL OR due<=?
                ORDER BY urgent DESC,jobs.rowid LIMIT 1
            ''', (time.time(),)).fetchone()
            pending = db.execute('SELECT count(*) FROM jobs').fetchone()[0]
            if 'request' not in settings and pending:
                self.current = job[0] if job else None
                if self.stats['state'] not in ('running', 'waiting'):
                    self.stats.update(done=0, error='')
                self.stats.update(state='running' if job else 'waiting',
                                  total=self.stats['done'] + pending)
        if 'request' in settings:
            try:
                self.inventory(settings['request']=='full')
            finally:
                with connect(self.path) as db:
                    db.execute("DELETE FROM settings WHERE key='request'")
        elif job:
            folder, attempts, previous = job
            retry = None
            failure = None
            archive = False
            try:
                self.scan(folder, previous)
            except FilesChanging as exc:
                if previous is not None and bool(previous) != bool(exc.stamp):
                    attempts = 0
                if attempts < MAX_RETRIES:
                    retry = (folder, time.time() + QUIET_SECONDS, attempts + 1, exc.stamp)
                elif not exc.stamp and previous == '':
                    try:
                        archive = self.can_archive(folder)
                    except (OSError, ValueError):
                        logging.exception('Cannot verify music mount')
                    if not archive:
                        failure = 'Could not confirm removal. Check the music mount. Previous results retained.'
                else:
                    failure = 'Files still changing or missing after 10 retries. Rescan once the transfer finishes.'
            except Exception as exc:
                failure = str(exc)[:250]
                raise
            finally:
                with self.lock, connect(self.path) as db:
                    self.current = None
                    if not self.cancelled.is_set() and db.execute(
                            'SELECT 1 FROM jobs WHERE folder=?', (folder,)).fetchone():
                        if retry:
                            db.execute('INSERT OR REPLACE INTO retries VALUES(?,?,?,?)', retry)
                        else:
                            if archive:
                                db.execute('INSERT OR IGNORE INTO removed VALUES(?,?)', (folder, now()))
                                db.execute('DELETE FROM failures WHERE folder=?', (folder,))
                            if failure:
                                record_failure(db, folder, failure)
                                self.stats['error'] = failure
                            db.execute('DELETE FROM jobs WHERE folder=?', (folder,))
                            self.stats['done'] += 1
        elif not pending and not self.cancelled.is_set():
            self.stats['state'] = 'idle'

    def run(self):
        while True:
            try:
                self.step()
            except Exception as exc:
                logging.exception('Audit job failed')
                self.stats.update(state='running', error=str(exc)[:300])
                time.sleep(2)
            if self.stats['state'] != 'running':
                time.sleep(1)
