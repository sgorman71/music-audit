"""Atomic album snapshots and durable review history."""
import hashlib
import json
import math
import os
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .level_rules import add_context, classify
from .policy import DEFAULTS, LEVEL_FLAGS, decision, policy, validate, views

PRIORITY = {
    'integrity': 1, 'partial_ar': 2, 'lossy': 3, 'padded': 4, 'upsampled': 5,
    'attenuation': 6, 'quiet': 6, 'vinyl': 6, 'imbalance': 6, 'diagnostic': 6,
    'uncertain': 7, 'error': 7, 'vinyl_possible': 7, 'quiet_dynamic': 7, 'quiet_verified': 7,
}
ORDER = list(PRIORITY)
STATUSES = ('Open', 'Accepted', 'Hold', 'TBD', 'Resolved')


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def backup_before_upgrade(db, path):
    if db.execute('PRAGMA user_version').fetchone()[0] >= 4:
        return
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='albums'").fetchone():
        return
    target = Path(path).with_name('audit-pre-0.3.0.sqlite')
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / 'backup.sqlite'
        with connect(staged) as backup:
            db.backup(backup)
            if backup.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise RuntimeError('Music Audit backup failed integrity check')
        os.replace(staged, target)


def setup(path):
    with connect(path) as db:
        backup_before_upgrade(db, path)
        db.execute('pragma journal_mode=WAL')
        db.executescript("""
        CREATE TABLE IF NOT EXISTS albums(
          id INTEGER PRIMARY KEY, folder TEXT UNIQUE, summary TEXT, stamp TEXT, tracks TEXT);
        CREATE TABLE IF NOT EXISTS history(album_id INTEGER, summary TEXT, tracks TEXT);
        CREATE INDEX IF NOT EXISTS history_album ON history(album_id);
        CREATE TABLE IF NOT EXISTS jobs(folder TEXT PRIMARY KEY, urgent INTEGER);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS decisions(artist TEXT, album TEXT, status TEXT, notes TEXT,
          PRIMARY KEY(artist,album));
        CREATE TABLE IF NOT EXISTS removed(folder TEXT PRIMARY KEY, archived_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS failures(folder TEXT PRIMARY KEY, message TEXT);
        CREATE TABLE IF NOT EXISTS retries(
          folder TEXT PRIMARY KEY, due REAL NOT NULL, attempts INTEGER NOT NULL, stamp TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS clear_retry AFTER DELETE ON jobs
          BEGIN DELETE FROM retries WHERE folder=OLD.folder; END;
        CREATE TABLE IF NOT EXISTS views(
          name TEXT PRIMARY KEY, query TEXT NOT NULL, home INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS events(
          id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, album_id INTEGER, artist TEXT, album TEXT,
          kind TEXT, status TEXT, findings TEXT);
        CREATE TABLE IF NOT EXISTS trend(
          day TEXT PRIMARY KEY, total INTEGER, open INTEGER, clean INTEGER);
        PRAGMA user_version=4;
        """)

        # Commit the decision history and migration marker together.
        if db.execute("INSERT OR IGNORE INTO settings VALUES('accepted_minor_v1','1')").rowcount:
            for key, raw in db.execute("""
                    SELECT id,summary FROM albums
                    WHERE folder NOT IN (SELECT folder FROM failures)""").fetchall():
                row = json.loads(raw)
                if minor_only(row['findings']) and row['status'] != 'Accepted':
                    review(db, key, 'Accepted', row['notes'], manual=False)
        record_day(db)


def minor_only(flags):
    return bool(flags) and set(flags) <= {'diagnostic', 'uncertain'}


def flagged_tracks(tracks):
    return {t['path']: set(t['findings']) for t in tracks if t['findings']}


def summarize(folder, tracks, scanned, levels=None, settings=None):
    if levels is not None:
        classify(tracks, levels, settings or DEFAULTS)
    codes = {f for t in tracks for f in t['findings']}
    flags = [f for f in ORDER if f in codes]
    formats = sorted({f"{t['format'].upper()} {t['bits']}/{t['rate']/1000:g}" for t in tracks})
    summary = dict(folder=folder, artist=tracks[0]['artist'], album=tracks[0]['album'],
                findings=flags, total=len(tracks), affected=sum(bool(t['findings']) for t in tracks),
                priority=min((PRIORITY[f] for f in flags), default=7), format=', '.join(formats),
                scanned=scanned, status=decision(flags, settings or DEFAULTS), notes='')
    if levels is not None:
        summary['levels'] = levels
    return summary


def save(db, folder, tracks, stamp, scanned=None):
    levels = None
    if tracks and all('levels' in t for t in tracks):
        from .levels import VERSION, summarize as pool_levels
        levels = dict(pool_levels([t['levels'] for t in tracks]), version=VERSION)
        tracks = [dict(t, levels=_checked_metrics(t['levels'])) for t in tracks]
    summary = summarize(folder, tracks, scanned or now(), levels, policy(db))
    summary['manual'] = False
    old = db.execute('SELECT * FROM albums WHERE folder=?', (folder,)).fetchone()
    if old:
        prev = json.loads(old['summary'])
        summary['notes'] = prev['notes']
        changed = flagged_tracks(json.loads(old['tracks'])) != flagged_tracks(tracks)
        if not changed:
            summary['status'] = prev['status']
            summary['manual'] = is_manual(prev)
            if 'reviewed' in prev:
                summary['reviewed'] = prev['reviewed']
        if old['stamp'] != stamp or changed:
            db.execute('INSERT INTO history VALUES(?,?,?)', (old['id'], old['summary'], old['tracks']))
    if stamp == 'legacy' and not old:
        imported = db.execute('SELECT status,notes FROM decisions WHERE artist=? AND album=?',
                              (summary['artist'], summary['album'])).fetchone()
        if imported and 'integrity' not in summary['findings']:
            summary.update(dict(imported))
            summary['manual'] = True
    recovered = db.execute('DELETE FROM failures WHERE folder=?', (folder,)).rowcount
    db.execute("DELETE FROM removed WHERE folder=?", (folder,))
    db.execute("""INSERT INTO albums(folder,summary,stamp,tracks) VALUES(?,?,?,?)
                  ON CONFLICT(folder) DO UPDATE SET summary=excluded.summary,
                  stamp=excluded.stamp,tracks=excluded.tracks""",
               (folder, json.dumps(summary), stamp, json.dumps(tracks, allow_nan=False)))


    if not old or changed or recovered:
        key = db.execute('SELECT id FROM albums WHERE folder=?', (folder,)).fetchone()[0]
        if 'error' in summary['findings']:
            kind = 'error'
        elif not old:
            kind = 'added'
        elif (not summary['findings'] or (prev['findings'] and (
                set(summary['findings']) < set(prev['findings']) or
                (summary['findings'] == prev['findings'] and summary['affected'] < prev['affected'])))):
            kind = 'improved'
        else:
            kind = 'changed'
        event(db, key, kind, summary)


def is_manual(row):
    # Older snapshots did not distinguish user reviews from bulk decisions.
    return row.get('manual', 'reviewed' in row or bool(row['notes'])
                   or row['status'] != decision(row['findings'], DEFAULTS))


def review(db, key, status, notes, manual=True):
    if status not in STATUSES or not isinstance(notes, str) or len(notes) > 4000:
        raise ValueError('Invalid review')
    row = db.execute('SELECT summary FROM albums WHERE id=?', (key,)).fetchone()
    if not row:
        raise KeyError(key)
    s = json.loads(row[0])
    db.execute('INSERT INTO history VALUES(?,?,NULL)', (key, row[0]))
    s.update(status=status, notes=notes, reviewed=now(), manual=manual)
    db.execute('UPDATE albums SET summary=? WHERE id=?', (json.dumps(s), key))


def with_failure(summary, message):
    if message:
        summary['status'] = 'Open'
        summary['notes'] = 'Last attempt failed. Showing previous results. ' + message + ' ' + summary['notes']
        if 'error' not in summary['findings']:
            summary['findings'].append('error')
    return summary


def albums(db, settings=None):
    settings = settings or policy(db)
    rows = db.execute("""
        SELECT id,summary,jobs.folder,message,due FROM albums
        LEFT JOIN jobs USING(folder) LEFT JOIN failures USING(folder)
        LEFT JOIN retries USING(folder)
        WHERE albums.folder NOT IN (SELECT folder FROM removed)
    """)
    result = []
    for i, s, j, message, due in rows:
        row = with_failure(json.loads(s), message)
        below = (row['affected'] < settings['min_tracks'] or
                 row['affected'] * 100 < row['total'] * settings['min_percent'])
        if below and row['findings'] and not {'error','integrity'}.intersection(row['findings']):
            row['priority'] = 9
        result.append(dict(row, id=i, retry_at=due, job='waiting' if due else 'queued' if j else ''))
    add_context(result)
    return result


def details(db, key):
    row = db.execute('SELECT summary,tracks,message FROM albums LEFT JOIN failures USING(folder) WHERE id=?', (key,)).fetchone()
    if not row:
        raise KeyError(key)
    history = [json.loads(r[0]) for r in db.execute(
        'SELECT summary FROM history WHERE album_id=? ORDER BY rowid DESC', (key,))]
    summary = with_failure(json.loads(row[0]), row[2])
    if 'levels' in summary:
        others = [json.loads(s) for s, in db.execute('SELECT summary FROM albums WHERE id<>? AND folder NOT IN (SELECT folder FROM removed)', (key,))]
        add_context([summary, *others])
    return dict(summary, id=key, tracks=json.loads(row[1]), history=history)


def event(db, key, kind, row):
    db.execute('''INSERT INTO events(at,album_id,artist,album,kind,status,findings)
                  VALUES(?,?,?,?,?,?,?)''',
               (now(), key, row['artist'], row['album'], kind, row['status'], json.dumps(row['findings'])))


def record_failure(db, folder, message):
    first = db.execute('INSERT OR IGNORE INTO failures VALUES(?,?)', (folder, message)).rowcount
    if not first:
        db.execute('UPDATE failures SET message=? WHERE folder=?', (message, folder))
        return
    row = db.execute('SELECT id,summary FROM albums WHERE folder=?', (folder,)).fetchone()
    if row:
        event(db, row[0], 'error', with_failure(json.loads(row[1]), message))
    else:
        event(db, None, 'error', dict(artist=Path(folder).parent.name, album=Path(folder).name,
                                      findings=['error'], status='Open'))


def counts(rows):
    return dict(day=now()[:10], total=len(rows),
                open=sum(r['status'] == 'Open' and bool(r['findings']) for r in rows),
                clean=sum(not r['findings'] for r in rows))


def record_day(db, day=None):
    snapshot = counts(albums(db))
    if day:
        snapshot['day'] = day
    db.execute("INSERT OR REPLACE INTO trend VALUES(:day,:total,:open,:clean)", snapshot)


def dashboard(db, rows, settings):
    events = [dict(row, findings=json.loads(row['findings'])) for row in db.execute(
        'SELECT * FROM events WHERE album_id NOT IN (SELECT id FROM albums JOIN removed USING(folder)) ORDER BY id DESC LIMIT 250')]
    today = counts(rows)
    trend = [dict(row) for row in db.execute(
        'SELECT * FROM trend WHERE day<? ORDER BY day DESC LIMIT 89', (today['day'],))]
    return dict(events=events, trend=trend[::-1] + [today], settings=settings,
                defaults=DEFAULTS, views=views(db))


def _reclassify(row, raw_tracks, settings):
    updated = dict(row)
    updated['status'] = decision(row['findings'], settings)
    if 'levels' in row:
        tracks = json.loads(raw_tracks)
        old_flags = flagged_tracks(tracks)
        summary = summarize(row['folder'], tracks, row['scanned'], row['levels'].copy(), settings)
        if old_flags != flagged_tracks(tracks) or row['levels'] != summary['levels']:
            summary['notes'] = row['notes']
            return summary, json.dumps(tracks, allow_nan=False)
    if updated['status'] != row['status']:
        return updated, None
    return None


def update_policy(db, body):
    settings = body.get('settings')
    validate(settings)
    for field in ('override', 'preview', 'apply'):
        if field in body and type(body[field]) is not bool:
            raise ValueError('Expected true or false')
    changes = []
    groups = Counter()
    inputs = [policy(db), settings, bool(body.get('override'))]
    digest = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode())
    if body.get('preview') or body.get('apply'):
        # Stream track evidence one album at a time. Only retain affected IDs.
        records = db.execute("""SELECT id,summary,tracks FROM albums
                                WHERE folder NOT IN (SELECT folder FROM failures) AND folder NOT IN (SELECT folder FROM removed) ORDER BY id""")
        for key, raw, raw_tracks in records:
            row = json.loads(raw)
            if not body.get('override') and is_manual(row):
                continue
            refreshed = _reclassify(row, raw_tracks, settings)
            if refreshed:
                updated, _ = refreshed
                changes.append(key)
                groups[row['status'], updated['status']] += 1
                # Bind previews to the actual evidence, review status and notes.
                digest.update(str(key).encode())
                digest.update(raw.encode())
                digest.update(raw_tracks.encode())
    token = digest.hexdigest()
    if not body.get('preview'):
        if body.get('apply'):
            if body.get('token') != token:
                raise ValueError('Library or rules changed. Preview again before applying.')
            for key in changes:
                raw, raw_tracks = db.execute('SELECT summary,tracks FROM albums WHERE id=?', (key,)).fetchone()
                updated, new_tracks = _reclassify(json.loads(raw), raw_tracks, settings)
                db.execute('INSERT INTO history VALUES(?,?,?)', (key, raw, raw_tracks if new_tracks else None))
                updated.update(manual=False, reviewed=now())
                db.execute('UPDATE albums SET summary=?, tracks=? WHERE id=?',
                           (json.dumps(updated), new_tracks or raw_tracks, key))
        db.execute("INSERT OR REPLACE INTO settings VALUES('policy',?)", (json.dumps(settings),))
    return dict(count=len(changes), token=token,
                changes=[{'from': old, 'to': new, 'count': count}
                         for (old, new), count in groups.items()])


def bulk_review(db, keys, status, notes):
    if not isinstance(notes, str):
        raise ValueError('Invalid notes')
    for key in keys:
        row = db.execute('SELECT summary FROM albums WHERE id=?', (key,)).fetchone()
        if not row:
            raise KeyError(key)
        existing = json.loads(row[0])['notes']
        review(db, key, status, '\n'.join(filter(None, (existing, notes))))


def _checked_metrics(values, album=False):
    fields = ['seconds', 'lufs', 'peak', 'sample', 'plr', 'lra', 'lr', 'vinyl', 'rpm',
              'resonance', 'edge_db']
    if album:
        fields += ['vinyl_tracks', 'eligible', 'med_lufs', 'med_peak']
    if not isinstance(values, dict) or not set(fields).issubset(values):
        raise ValueError('Incomplete level measurements')
    for key in fields:
        value = values[key]
        if value is None and key not in {'seconds', 'vinyl', 'vinyl_tracks', 'eligible'}:
            continue
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError('Invalid measurement: ' + key)
    if not 0 <= values['vinyl'] <= 100 or values['seconds'] < 0:
        raise ValueError('Level measurements out of range')
    return {key: values[key] for key in fields}


def import_levels(db, folder, metrics, stamp, album=None):
    """Merge a verified native inventory into a caller-owned transaction.

    No scan timestamps, unrelated findings, queue entries or failure states change.
    """
    from .levels import VERSION, summarize as pool_levels
    row = db.execute("""SELECT * FROM albums WHERE folder=? AND stamp=?
                       AND folder NOT IN (SELECT folder FROM failures)""", (folder, stamp)).fetchone()
    if not row or stamp in ('legacy', 'incomplete'):
        return 'skipped'
    tracks = json.loads(row['tracks'])
    by_path = {unicodedata.normalize('NFC', name): value for name, value in metrics.items()}
    names = [unicodedata.normalize('NFC', t['path']) for t in tracks]
    if (not names or len(metrics) != len(by_path) or len(names) != len(by_path)
            or set(names) != set(by_path)):
        return 'skipped'
    previous = json.loads(row['summary'])
    if 'error' in previous['findings'] or 'integrity' in previous['findings']:
        return 'skipped'
    measured = [by_path[name] for name in names]
    if album is None:
        album = pool_levels(measured)
    levels = dict(_checked_metrics(album, album=True), version=VERSION)
    unchanged = all(previous.get('levels', {}).get(k) == v for k, v in levels.items())
    for t, m in zip(tracks, measured, strict=True):
        clean = _checked_metrics(m)
        unchanged = unchanged and t.get('levels') == clean
        t['levels'] = clean
    if unchanged:
        return 'unchanged'
    settings = policy(db)
    updated = summarize(folder, tracks, previous['scanned'], levels, settings)
    added = (set(updated['findings']) - set(previous['findings'])) & LEVEL_FLAGS
    actionable = added - set(settings['accept'])
    # Preserve even old manual resolutions of unrelated issues on informational imports.
    if not actionable and (is_manual(previous) or not added):
        updated['status'] = previous['status']
        updated['manual'] = is_manual(previous)
        if 'reviewed' in previous:
            updated['reviewed'] = previous['reviewed']
    else:
        updated['manual'] = False
    updated['notes'] = previous['notes']
    if previous['findings'] != updated['findings'] or previous['status'] != updated['status']:
        db.execute('INSERT INTO history VALUES(?,?,?)', (row['id'], row['summary'], row['tracks']))
    db.execute('UPDATE albums SET summary=?, tracks=? WHERE id=?',
               (json.dumps(updated, allow_nan=False), json.dumps(tracks, allow_nan=False), row['id']))
    if actionable:
        event(db, row['id'], 'changed', updated)
        if previous['status'] != 'Open':
            return 'reopened'
    return 'updated'
