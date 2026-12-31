"""Run inside the NAS container. Preview on an isolated backup before committing."""
import argparse
import hashlib
import json
import math
import os
import sys
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.levels import VERSION
from app.storage import connect, import_levels
from app.worker import files, fingerprint


def canonical(text):
    return unicodedata.normalize('NFC', text)


def valid_metrics(m, album=False):
    fields = {'seconds','lufs','peak','sample','plr','lra','lr','edge_db','vinyl','rpm','resonance'}
    if album:
        fields.update(('vinyl_tracks','eligible','med_lufs','med_peak'))
    if not isinstance(m, dict) or m.keys() != fields:
        return False
    if any(v is not None and (type(v) not in (int, float) or not math.isfinite(v)
                              or abs(v) > 1e7) for v in m.values()):
        return False
    return (m['seconds'] is not None and m['seconds'] >= 0 and m['vinyl'] is not None
            and 0 <= m['vinyl'] <= 100 and (m['rpm'] is None or 30 <= m['rpm'] <= 48)
            and (m['lufs'] is None or -71 <= m['lufs'] <= 60))


def load(source, expected=None):
    records = {}
    digest = hashlib.sha256()
    with source.open('rb') as stream:
        for line in stream:
            digest.update(line)
            r = json.loads(line)
            folder = canonical(r['folder'])
            if (not folder or Path(folder).is_absolute() or '..' in Path(folder).parts
                    or folder in records or r['version'] != VERSION or not r['files']
                    or len(r['files']) != len(r['tracks']) or not valid_metrics(r['album'], True)):
                raise ValueError('Invalid album or duplicate normalized folder')
            entries = {}
            for (name, size, ns), track in zip(r['files'], r['tracks'], strict=True):
                key = canonical(name)
                if (not key or key in entries or Path(key).name != key or key in ('.','..')
                        or type(size) is not int or size < 1 or type(ns) is not int
                        or not valid_metrics(track)):
                    raise ValueError('Invalid measurement or ambiguous file name')
                entries[key] = (size, ns // 100, track)
            records[folder] = (entries, r['album'])
    if not records or (expected and digest.hexdigest() != expected):
        raise ValueError('Empty export or checksum mismatch')
    return records


def merge(db, root, records):
    native = {}
    for folder, stamp in db.execute('SELECT folder,stamp FROM albums'):
        key = canonical(folder)
        if key in native:
            raise ValueError('Ambiguous database folder')
        native[key] = folder, stamp
    results = {}
    for key, (entries, album) in records.items():
        results[key] = 'skipped'
        if key not in native:
            continue
        folder, stored = native[key]
        try:
            paths = files(root, folder)
            stamp = fingerprint(paths)
        except (FileNotFoundError, NotADirectoryError):
            continue
        if stored != stamp or len(paths) != len(entries):
            continue
        metrics = {}
        seen = set()
        for name, size, ns in json.loads(stamp):
            k = canonical(name)
            if k in seen or k not in entries or entries[k][:2] != (size, ns // 100):
                break
            seen.add(k)
            metrics[str(Path(folder) / name)] = dict(entries[k][2])
        else:
            results[key] = import_levels(db, folder, metrics, stamp, album=dict(album))
    return results


def check(db):
    if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
        raise RuntimeError('SQLite integrity check failed')


def transfer(path, root, records, apply=False):
    if not path.is_file():
        raise FileNotFoundError(path)
    root = root.resolve(strict=True)
    if path.resolve().is_relative_to(root):
        raise ValueError('Data must be outside music')
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp, connect(path) as db:
        if db.execute('PRAGMA user_version').fetchone()[0] != 4:
            raise ValueError('Start Music Audit 0.3.0 before importing')
        if apply:
            db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT count(*) FROM jobs').fetchone()[0]:
            raise ValueError('Wait for the scan queue to finish before import')
        backup = Path(tmp) / 'backup.sqlite'
        with connect(path) as reader, connect(backup) as copy:
            reader.backup(copy)
            check(copy)
        if apply:
            # Publish the closed backup without overwriting any earlier snapshots.
            backup = backup.rename(path.parent / ('audit-before-levels-' + Path(tmp).name + '.sqlite'))
            print('Backup:', backup.name, flush=True)
        with connect(backup) as copy, connect(Path(tmp) / 'trial.sqlite') as trial:
            copy.backup(trial)
            trial.execute('BEGIN IMMEDIATE')
            plan = merge(trial, root, records)
            check(trial)
        print('Preview:', dict(Counter(plan.values())), flush=True)
        if apply:
            actual = merge(db, root, records)
            if actual != plan:
                raise RuntimeError('Library changed since preview. Import rolled back.')
            check(db)
    if apply:
        print('Committed', flush=True)
    return plan


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    results = transfer(Path(os.getenv('DATA_ROOT', '/data')) / 'audit.sqlite',
                       Path(os.getenv('MUSIC_ROOT', '/music')), load(args.source, args.sha256), args.apply)
    for folder, status in results.items():
        if status == 'skipped':
            print('Skipped:', folder)
