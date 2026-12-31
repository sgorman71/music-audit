"""Reconcile prior exports without modifying their sources."""
import argparse
import csv
import json
import os
import sqlite3
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.storage import connect, save, setup, review
from app.worker import files, fingerprint, fail


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)


def status(name):
    if name in ('On hold', 'Awaiting rip'):
        return 'Hold'
    if name.startswith(('Keep', 'Accepted')):
        return 'Accepted'
    if name.startswith(('Resolved', 'Resolution flag cleared')):
        return 'Resolved'
    return 'TBD' if name in ('TBD', 'Edition review') else 'Open'


def canonical(value):
    return unicodedata.normalize('NFC', value)


def inventory(root):
    """Collect fingerprints on the scanner host, retaining its timestamp precision."""
    root = root.resolve(strict=True)
    result = {}
    for base, dirs, _ in os.walk(root, onerror=fail):
        dirs[:] = [name for name in dirs if not name.startswith(('.', '@', '#'))]
        folder = str(Path(base).relative_to(root))
        paths = files(root, folder)
        if paths:
            result[folder] = fingerprint(paths)
    if not result:
        raise ValueError('Empty library')
    return result


def match_album(tracks, folder, stamp):
    """Match the entire SMB inventory at 100 ns precision or reuse nothing."""
    entries = json.loads(stamp)
    if Path(folder).is_absolute() or '..' in Path(folder).parts or any(
            name in ('', '.', '..') or Path(name).name != name for name, _, _ in entries):
        raise ValueError('Invalid native path')
    native = {canonical(name): (name, size, ns) for name, size, ns in entries}
    names = [canonical(Path(t['path']).name) for t in tracks]
    if len(native) != len(entries) or len(set(names)) != len(tracks) or set(names) != native.keys():
        return False
    for track, name in zip(tracks, names):
        _, size, ns = native[name]
        saved_size, saved_ns = map(int, track['evidence']['legacy_stamp'].split(':'))
        if size != saved_size or ns // 100 * 100 != saved_ns:
            return False
    for track, name in zip(tracks, names):
        track['path'] = str(Path(folder) / native[name][0])
    return True


def load(root, dest=None, native=None, overrides=None):
    source = root/'full-library'
    comparison = {r['path']: r for r in rows(root/'deep-review/track-comparison.csv')}
    csv_path = source/'track-results.csv'
    scanned = datetime.fromtimestamp(csv_path.stat().st_mtime, timezone.utc).isoformat()
    groups = defaultdict(list)
    with sqlite3.connect((source/'music-audit.sqlite').resolve().as_uri()+'?mode=ro', uri=True) as old:
        stamps = dict(old.execute('SELECT path,stamp FROM files WHERE active'))
        spectra = {path: json.loads(raw) for path, raw in old.execute(
            'SELECT path,spectrum FROM files WHERE active AND spectrum IS NOT NULL')}
    seen = set()
    for r in rows(csv_path):
        folder = r['folder']
        rel = Path(folder)/r['file']
        if rel.is_absolute() or '..' in rel.parts or r['path'] not in stamps or (
                r['path'] in seen or not Path(r['path']).is_absolute() or
                not r['path'].endswith('/' + str(rel))):
            raise ValueError('Inconsistent legacy inventory')
        seen.add(r['path'])
        spectrum = spectra.get(r['path'], {})
        spectrum.pop('filepath', None)
        deep = comparison.get(r['path'], {})
        flags = []
        if r['integrity'] == 'Failed':
            flags.append('integrity')
        if r['accuraterip']=='Mismatch':
            flags.append('partial_ar' if r['disc_result']=='Partial mismatch' else 'uncertain')
        if deep.get('finding')=='Strong agreement':
            flags.append('lossy')
        elif r['verdict'] in ('FAKE_CERTAIN','SUSPICIOUS'):
            flags.append('uncertain')
        if r['resolution']=='UPSAMPLED':
            flags.append('upsampled')
        if r['resolution']=='PADDED_DEPTH' and 'uncertain' not in flags:
            flags.append('uncertain')
        if r['diagnostics'] or r['verdict'] in ('WARNING', 'NOT_ASSESSED') or any(
                spectrum.get(k) for k in ('has_clipping','has_dc_offset','has_silence_issue','duration_mismatch')):
            flags.append('diagnostic')
        evidence = {k:v for k,v in r.items() if k not in ('path','folder')}
        evidence.update(legacy_stamp=stamps[r['path']], deep={k:v for k,v in deep.items() if k!='path'})
        evidence['spectrum'] = spectrum
        if deep:
            evidence['extended'] = dict(verdict=deep['extended'], score=deep['long_score'],
                                        cutoff_freq=deep['long_cutoff'], reason=deep['reason'])
            evidence['cnn'] = dict(p_cal=float(deep['cnn']) if deep['cnn'] else None,
                                   abstained=deep['abstained']=='True', spread=deep['spread'],
                                   n_windows=deep['windows'])
        groups[folder].append(dict(path=str(rel), artist=r['artist'], album=r['album'],
            title=r['file'], track=int(r['track'] or 0), disc=int(r['disc'] or 1), rate=int(r['rate'] or 0),
            bits=int(r['bits'] or 0), duration=float(r['duration'] or 0), format=r['format'],
            integrity=r['integrity'], verdict=r['verdict'], accuraterip=r['accuraterip'],
            findings=flags, evidence=evidence))
    if len(stamps)!=sum(map(len,groups.values())):
        raise ValueError('Counts do not match')
    decisions = [(r['Artist'],r['Release'],status(r['Status']),r['Status']+' — '+r['Notes'])
                 for r in rows(root/'music-review-tracker.csv')]
    index = defaultdict(list)
    for folder,tracks in groups.items():
        index[tracks[0]['artist'],tracks[0]['album']].append(folder)
    print(len(groups),'folders,',len(stamps),'tracks,',len(comparison),'deep results,',len(decisions),'reviews')
    mapped = {}
    for artist, album, decision, note in decisions:
        override = (overrides or {}).get(artist, {}).get(album)
        candidates = [override] if override else index[artist,album]
        if len(candidates) != 1 or candidates[0] not in groups:
            print('Check edition:', artist, album)
            continue
        if candidates[0] in mapped:
            raise ValueError('Multiple reviews assigned to the same folder')
        mapped[candidates[0]] = (decision, note)
    reusable = {}
    if native is not None:
        by_name = {canonical(f): f for f in native}
        if not native or len(by_name) != len(native):
            raise ValueError('Empty or ambiguous native inventory')
        for original, tracks in groups.items():
            folder = by_name.get(canonical(original))
            if folder and match_album(tracks, folder, native[folder]):
                if folder in reusable:
                    raise ValueError('Ambiguous source folders')
                reusable[folder] = (original, tracks, native[folder])
        print(len(reusable), 'unchanged albums,', len(native)-len(reusable), 'changed or new')
    else:
        reusable = {f: (f, tracks, 'legacy') for f, tracks in groups.items()}
    if native is not None:
        for folder in sorted(mapped.keys() - {source for source, _, _ in reusable.values()}):
            print('Verify review after rescan:', folder)
    if dest is None:
        return
    if dest.exists() and dest.stat().st_size:
        if dest.samefile(source/'music-audit.sqlite'):
            raise ValueError('Cannot modify the original audit')
        with sqlite3.connect(dest.resolve().as_uri()+'?mode=ro', uri=True) as check:
            if not {'albums','decisions','jobs','history'} <= {r[0] for r in check.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}:
                raise ValueError('Destination belongs to another application')
    setup(dest)
    with connect(dest) as db:
        existing = {row[0] for row in db.execute('SELECT folder FROM albums')}
        for folder, (original, tracks, stamp) in reusable.items():
            if folder in existing:
                continue
            save(db, folder, tracks, stamp, scanned)
            if original in mapped:
                decision, note = mapped[original]
                if any('integrity' in t['findings'] for t in tracks) and decision != 'Hold':
                    decision = 'Open'
                key = db.execute('SELECT id FROM albums WHERE folder=?', (folder,)).fetchone()[0]
                review(db, key, decision, note)
        print('Added',len(set(reusable)-existing),'albums')


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root',type=Path,nargs='?')
    parser.add_argument('--export-inventory',type=Path,metavar='MUSIC_ROOT')
    parser.add_argument('--inventory',type=Path)
    parser.add_argument('--review-map',type=Path)
    parser.add_argument('--apply', type=Path, metavar='DATABASE')
    args = parser.parse_args()
    if args.export_inventory:
        print(json.dumps(inventory(args.export_inventory)))
    elif args.root:
        load(args.root, args.apply,
             json.loads(args.inventory.read_text()) if args.inventory else None,
             json.loads(args.review_map.read_text()) if args.review_map else None)
    else:
        parser.error('Provide an export directory or --export-inventory')
