import csv
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.storage import connect, details, review
from app.worker import Worker

spec = importlib.util.spec_from_file_location('prior_audit', Path(__file__).resolve().parents[1]/'scripts/import.py')
prior = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prior)


class ImportTests(unittest.TestCase):
    def test_timestamp_precision_and_unicode(self):
        tracks = [dict(path='Cafe\u0301/01-e\u0301.flac', evidence={'legacy_stamp':'30:1200'})]
        stamp = json.dumps([['01-é.flac', 30, 1299]])
        self.assertTrue(prior.match_album(tracks, 'Café', stamp))
        self.assertEqual(tracks[0]['path'], 'Café/01-é.flac')

    def test_changed_and_ambiguous_track_sets(self):
        tracks = [dict(path='A/é.flac', evidence={'legacy_stamp':'30:1200'})]
        for entries in ([], [['é.flac',31,1200]], [['é.flac',30,1300]],
                        [['other.flac',30,1200]], [['é.flac',30,1200],['extra.flac',10,1250]],
                        [['é.flac',30,1200],['e\u0301.flac',30,1200]]):
            with self.subTest(entries=entries):
                self.assertFalse(prior.match_album(tracks, 'A', json.dumps(entries)))
        with self.assertRaises(ValueError):
            prior.match_album(tracks, '../A', json.dumps([['é.flac',30,1200]]))

    def test_incremental_scan_after_import(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            music = root/'music'
            src = root/'full-library'
            src.mkdir()
            (root/'deep-review').mkdir()
            (root/'deep-review/track-comparison.csv').write_text('path,finding\n')
            (root/'music-review-tracker.csv').write_text('Artist,Release,Status,Notes\nBand,Album,On hold,Wait\n')
            (music/'Band').mkdir(parents=True)
            audio = music/'Band/one.flac'
            audio.write_bytes(b'example')
            stamp = f'7:{audio.stat().st_mtime_ns//100*100}'
            item = dict(path='/old/Band/one.flac', file='one.flac', folder='Band', artist='Band',
                        album='Album', integrity='Pass', accuraterip='Verified', verdict='AUTHENTIC',
                        resolution='NOT_HIRES', diagnostics='', track='1', disc='1', rate='44100',
                        bits='16', duration='202', format='flac')
            with (src/'track-results.csv').open('w', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=item)
                writer.writeheader()
                writer.writerow(item)
            with sqlite3.connect(src/'music-audit.sqlite') as db:
                db.execute('create table files(path,stamp,spectrum,active)')
                db.execute('insert into files values(?,?,?,1)', (item['path'],stamp,'{"score":0}'))
            db.close()
            worker = Worker(music, root/'data')
            native = prior.inventory(music)
            prior.load(root, worker.path, native)
            with connect(worker.path) as db:
                self.assertEqual(details(db,1)['status'], 'Hold')
                review(db,1,'Accepted','New decision')
            prior.load(root, worker.path, native)
            with connect(worker.path) as db:
                self.assertEqual(details(db,1)['notes'], 'New decision')
                self.assertEqual(db.execute('select count(*) from albums').fetchone()[0],1)
            worker.inventory(False)
            self.assertEqual(worker.stats['total'],0)
            audio.write_bytes(b'changed length')
            worker.inventory(False)
            self.assertEqual(worker.stats['total'],1)
