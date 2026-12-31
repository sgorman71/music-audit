"""Read-only, resumable album measurements. Keep the checkpoint on a local disk."""
import argparse
import json
import os
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import levels
from app.worker import AUDIO, fail, files, fingerprint


def inventory(root):
    for base, dirs, names in os.walk(root, onerror=fail):
        dirs[:] = sorted(d for d in dirs if not d.startswith(('.', '#', '@')))
        if any(not n.startswith('.') and Path(n).suffix.lower() in AUDIO for n in names):
            yield str(Path(base).relative_to(root))


def scan(root, folders, checkpoint, output, workers):
    root = root.resolve(strict=True)
    if any(p.resolve().is_relative_to(root) for p in (checkpoint, output)):
        raise ValueError("Keep exports outside the music library")
    if checkpoint.resolve() == output.resolve():
        raise ValueError("Choose distinct output and checkpoint paths")
    if not folders or len(set(folders)) != len(folders):
        raise ValueError("Empty or duplicate folder list")
    start = time.monotonic()
    lock = threading.Lock()
    cache = sqlite3.connect(checkpoint, check_same_thread=False)
    cache.execute('PRAGMA journal_mode=WAL')
    cache.execute('CREATE TABLE IF NOT EXISTS measurements(folder TEXT PRIMARY KEY, version INT, stamp TEXT, result TEXT)')

    def analyze(folder):
        paths = files(root, folder)
        stamp = fingerprint(paths)
        with lock:
            hit = cache.execute('SELECT result FROM measurements WHERE folder=? AND version=? AND stamp=?',
                                (folder, levels.VERSION, stamp)).fetchone()
        if hit:
            return hit[0], len(paths), True
        entries = json.loads(stamp)
        if any(time.time() - ns / 1e9 < 60 for _, _, ns in entries):
            raise ValueError("Files too recent, retry after transfer")
        tracks = [levels.measure(p) for p in paths]
        album = levels.summarize(tracks)
        for track in tracks:
            track.pop('_blocks', None)
        if fingerprint(files(root, folder)) != stamp:
            raise ValueError("Album changed during measurement")
        result = json.dumps(dict(version=levels.VERSION, folder=folder, files=entries, tracks=tracks,
                                 album=album), allow_nan=False, separators=(',', ':'))
        with lock, cache:
            cache.execute('INSERT OR REPLACE INTO measurements VALUES(?,?,?,?)',
                          (folder, levels.VERSION, stamp, result))
        return result, len(paths), False

    done = errors = count = cached = 0
    temp = output.with_name(output.name + '.partial')
    try:
        with temp.open('w', encoding='utf-8') as export, ThreadPoolExecutor(workers) as pool:
            pending = {pool.submit(analyze, f): f for f in folders}
            for job in as_completed(pending):
                done += 1
                try:
                    line, n, hit = job.result()
                except Exception as exc:
                    errors += 1
                    print('SKIP', pending[job], type(exc).__name__, str(exc).replace(str(root), '')[:250], flush=True)
                else:
                    count += n
                    cached += hit
                    print(line, file=export, flush=True)
                if done <= 10 or done % 10 == 0 or done == len(folders):
                    print(f'{done}/{len(folders)} albums, {count} tracks, {cached} cached, {errors} skipped, '
                          f'{time.monotonic()-start:.1f}s', flush=True)
        os.replace(temp, output)
    finally:
        cache.close()
    return errors


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('checkpoint', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--workers', type=int, choices=range(1, 9), default=8)
    parser.add_argument('--folders', type=Path, help='Optional JSON array of relative folder names')
    args = parser.parse_args()
    os.umask(0o077)
    todo = json.loads(args.folders.read_text()) if args.folders else list(inventory(args.root))
    sys.exit(int(bool(scan(args.root, todo, args.checkpoint, args.output, args.workers))))
