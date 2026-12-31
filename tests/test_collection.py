"""Persistent collection preferences, upgrade and review API checks."""
import json
import os
import subprocess
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from app.analyze import _classify
from app.policy import DEFAULTS, policy
from app.server import build
from app.storage import (albums, connect, dashboard, details, record_failure, review,
                         save, setup, update_policy)
from app.worker import Worker


def tracks(*flags):
    return [dict(path='song.flac', artist='Example', album='Record', format='flac',
                 bits=16, rate=44100, findings=list(flags))]


class CollectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.worker = Worker(root / 'music', root / 'data')
        self.path = self.worker.path

    def test_upgrade_backup_includes_wal_and_remains_unchanged(self):
        backup = self.path.with_name('audit-pre-0.3.0.sqlite')
        self.assertFalse(backup.exists())
        with connect(self.path) as db:
            db.executescript('DROP TABLE views; DROP TABLE events; DROP TABLE trend; PRAGMA user_version=2;')
            db.execute('INSERT INTO jobs VALUES(?,0)', ('pending',))
            db.commit()
            setup(self.path)
            db.execute('DELETE FROM jobs')
        setup(self.path)
        with connect(backup) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 2)
            self.assertEqual(db.execute('SELECT folder FROM jobs').fetchone()[0], 'pending')
        with connect(self.path) as db:
            self.assertFalse(db.execute('SELECT * FROM jobs').fetchall())
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 4)

    def test_day_rollover_keeps_the_closing_count(self):
        self.worker.trend_day = '2020-01-01'
        with connect(self.path) as db:
            save(db, 'first', tracks('lossy'), 'a')
        with patch.dict(os.environ, SCAN_TIME='23:59'):
            self.worker.step()
        with connect(self.path) as db:
            review(db, 1, 'Hold', 'Waiting')
            trend = dashboard(db, albums(db), policy(db))['trend']
            self.assertEqual([row['open'] for row in trend], [1, 0])

    def test_events_trend_and_transient_errors(self):
        with connect(self.path) as db:
            save(db, 'first', tracks('lossy'), 'a')
            save(db, 'first', tracks('lossy'), 'b')
            save(db, 'first', tracks(), 'c')
            save(db, 'second', tracks('padded'), 'd')
            record_failure(db, 'second', 'Failed')
            record_failure(db, 'second', 'Failed again')
            data = dashboard(db, albums(db), policy(db))
            self.assertEqual([e['kind'] for e in data['events']], ['error', 'added', 'improved', 'added'])
            self.assertEqual(data['trend'][-1]['total'], 2)
            self.assertEqual(data['trend'][-1]['clean'], 1)
            self.assertEqual(data['trend'][-1]['open'], 1)
            self.assertEqual(update_policy(db, {'preview': True, 'override': True,
                                                'settings': dict(DEFAULTS, accept=['padded'])})['count'], 0)

    def test_rules_preserve_manual_reviews_and_reject_stale_preview(self):
        with connect(self.path) as db:
            for i in range(2):
                save(db, str(i), tracks('upsampled', 'diagnostic'), 'a')
            review(db, 2, 'Hold', 'Ordered')
            settings = dict(DEFAULTS, accept=['diagnostic', 'upsampled'])
            body = {'settings': settings, 'preview': True}
            preview = update_policy(db, body)
            self.assertEqual(preview['count'], 1)
            self.assertEqual(policy(db), DEFAULTS)
            self.assertEqual(update_policy(db, dict(body, override=True))['count'], 2)
            review(db, 1, 'TBD', 'Verify')
            with self.assertRaises(ValueError):
                update_policy(db, dict(body, preview=False, apply=True, token=preview['token']))
            preview = update_policy(db, dict(body, override=True))
            update_policy(db, dict(body, preview=False, override=True, apply=True, token=preview['token']))
            self.assertEqual(details(db, 2)['notes'], 'Ordered')
            self.assertEqual(details(db, 2)['status'], 'Accepted')
            self.assertEqual(details(db, 2)['history'][0]['status'], 'Hold')
            save(db, 'third', tracks('upsampled'), 'b')
            self.assertEqual(details(db, 3)['status'], 'Accepted')
            self.assertFalse(db.execute('SELECT * FROM jobs').fetchall())

    @patch.dict(os.environ, ML_PYTHON='test')
    @patch('app.analyze._run')
    def test_confidence_and_priority(self, run):
        cnn = dict(p_cal=0.85, n_windows=3, spread=0.02, abstained=False)
        run.return_value = subprocess.CompletedProcess([], 0, json.dumps({'song.flac':cnn}), '')
        settings = dict(DEFAULTS, confidence=0.8, min_tracks=2)
        rows = tracks()
        rows[0]['evidence'] = {'extended': {'verdict': 'SUSPICIOUS'}}
        _classify(rows, True, settings)
        self.assertEqual(rows[0]['findings'], ['lossy'])
        with connect(self.path) as db:
            save(db, 'one', rows, 'a')
            save(db, 'two', tracks('integrity'), 'b')
            update_policy(db, {'settings': settings})
            self.assertEqual([a['priority'] for a in albums(db)], [9,1])
            for invalid in [dict(windows=True), dict(spread=0), dict(accept=['error']),
                            dict(accept=['integrity']), dict(confidence=float('nan'))]:
                with self.assertRaises(ValueError):
                    update_policy(db, {'settings': settings | invalid})

    def test_http_collection(self):
        with connect(self.path) as db:
            save(db, 'one', tracks('lossy'), 'a')
            save(db, 'two', tracks('padded'), 'b')
            review(db, 1, 'Hold', 'Earlier')
        service = build(self.worker, ('127.0.0.1',0))
        self.addCleanup(service.server_close)
        threading.Thread(target=service.serve_forever, daemon=True).start()
        self.addCleanup(service.shutdown)
        client = HTTPConnection(*service.server_address, timeout=3)
        self.addCleanup(client.close)

        def call(path, body=None, expected=200):
            headers = {'X-Music-Audit': '1', 'Content-Type': 'application/json'}
            if service.auth:
                headers['Authorization'] = service.auth.decode()
            client.request('POST' if body else 'GET', '/api/' + path, json.dumps(body), headers)
            response = client.getresponse()
            data = json.loads(response.read())
            self.assertEqual(response.status, expected, data)
            return data

        call('bulk-review', dict(ids=[1,42], status='Accepted'), 404)
        self.assertEqual(call('albums')['albums'][0]['status'], 'Hold')
        call('bulk-review', dict(ids=[True], status='Accepted'), 400)
        call('bulk-review', dict(ids=[1,2], status='Accepted', notes='Now'))
        self.assertEqual(call('albums/1')['notes'], 'Earlier\nNow')
        self.assertEqual(call('albums/1')['history'][0]['status'], 'Hold')
        call('bulk-rescan', dict(ids=[1,2]))
        self.assertTrue(all(a['job']=='queued' for a in call('albums')['albums']))
        view = dict(name='Source', query=dict(artist='Band', codes=['lossy']), default=True)
        call('views', view)
        call('views', view, 400)
        call('views', dict(view, name='Later'))
        call('views', dict(name='Source', rename='Later'), 400)
        call('views', dict(name='Source', rename='Renamed'))
        call('views', dict(name='Later', delete=True))
        self.assertEqual(call('albums')['views'], [dict(view, name='Renamed', default=False)])
        call('settings', dict(settings=dict(DEFAULTS, min_percent=10)))
        self.assertEqual(call('albums')['settings']['min_percent'], 10)
