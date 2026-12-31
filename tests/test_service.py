import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from http.client import HTTPConnection

from app.server import build
from app.storage import albums, connect, details, review, save, setup
from app.worker import Worker, files


def result(path, flags):
    return dict(path=path, album='Record', artist='Artist', bits=16, rate=44100,
                format='flac', findings=flags)


class Service(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.music = root/'music'
        self.folder = self.music/'artist'/'release'
        self.folder.mkdir(parents=True)
        self.audio = self.folder/'one.flac'
        self.audio.write_bytes(b'synthetic')
        os.utime(self.audio, (1,1))
        self.w = Worker(self.music, root/'data')
        self.path = self.w.path

    def test_history(self):
        with connect(self.path) as db:
            track = result('x',['lossy'])
            save(db,'album',[track],'a')
            review(db,1,'Hold','Waiting')
            save(db,'album',[track],'a')
            self.assertEqual(albums(db)[0]['status'],'Hold')
            save(db,'album',[track],'b')
            self.assertEqual(albums(db)[0]['status'],'Hold')
            save(db,'album',[result('y',['lossy'])],'b')
            self.assertEqual(albums(db)[0]['status'],'Open')
            save(db,'album',[result('x',[])],'c')
            row = details(db,1)
            self.assertEqual(row['status'],'Resolved')
            self.assertEqual(row['history'][0]['findings'],['lossy'])

    def test_review_changes(self):
        with connect(self.path) as db:
            for flags in [['diagnostic'], ['uncertain'], ['uncertain','diagnostic']]:
                save(db,'album',[result('a',flags)],'a')
                self.assertEqual(details(db,1)['status'],'Accepted')
            review(db,1,'TBD','Keep')
            save(db,'album',[result('a',list(reversed(flags)))],'b')
            self.assertEqual(details(db,1)['status'],'TBD')
            save(db,'album',[result('a',flags+['lossy'])],'c')
            self.assertEqual(details(db,1)['status'],'Open')
            self.assertEqual(details(db,1)['notes'],'Keep')
            self.assertEqual(details(db,1)['history'][0]['status'],'TBD')

    def test_accept_once(self):
        with connect(self.path) as db:
            db.execute("DELETE FROM settings WHERE key=?", ("accepted_minor_v1",))
            for i, flags in enumerate([['uncertain'], [], ['lossy'], ['diagnostic']]):
                save(db,str(i),[result('a',flags)],'a')
                review(db,i+1,'Hold','Check')
            db.execute("INSERT INTO failures VALUES('3','failed')")
        setup(self.path)
        with connect(self.path) as db:
            self.assertEqual(details(db,1)['status'],'Accepted')
            self.assertEqual(details(db,1)['notes'],'Check')
            self.assertEqual(details(db,1)['history'][0]['status'],'Hold')
            for key in (2,3,4):
                self.assertEqual(json.loads(db.execute(
                    'SELECT summary FROM albums WHERE id=?',(key,)).fetchone()[0])['status'],'Hold')
            review(db,1,'Open','Check')
        setup(self.path)
        with connect(self.path) as db:
            self.assertEqual(details(db,1)['status'],'Open')

    @patch('app.worker.datetime')
    def test_schedule_delta_only(self, clock):
        from datetime import datetime
        clock.now.return_value = datetime(2027,1,1,4)
        with patch.object(self.w,'inventory') as inventory:
            for manual in (False, True):
                with connect(self.path) as db:
                    db.execute("INSERT OR REPLACE INTO settings VALUES('date','yesterday')")
                if manual:
                    self.w.request(full=True)
                self.w.step()
                inventory.assert_called_with(manual)

    def test_safety(self):
        (self.folder/'link.flac').symlink_to(self.audio)
        self.assertEqual(files(self.music,'artist/release'),[self.audio])
        with self.assertRaises(ValueError):
            files(self.music,'..')
        (self.w.data/'pilot.txt').write_text('')
        with self.assertRaises(ValueError):
            self.w.inventory(False)

    @patch('app.analyze.analyze_album')
    def test_queue(self, analyze):
        analyze.return_value = [result(str(self.audio),['upsampled'])]
        self.w.inventory(False)
        resumed = Worker(self.music,self.w.data)
        resumed.step()
        resumed.inventory(False)
        self.assertEqual(resumed.stats['total'],0)
        with connect(self.path) as db:
            self.assertEqual(details(db,1)['tracks'][0]['path'],'artist/release/one.flac')
            resumed.enqueue(db,1)
            resumed.enqueue(db,1)
            self.assertEqual(db.execute('SELECT count(*) FROM jobs').fetchone()[0],1)
        resumed.cancel()
        self.assertEqual(self.audio.read_bytes(),b'synthetic')

    @patch('app.analyze.analyze_album')
    def test_replaced_mid_scan(self, analyze):
        def replace(*args):
            self.audio.write_bytes(b'changed')
            return [result(str(self.audio),[])]
        analyze.side_effect = replace
        with self.assertRaisesRegex(ValueError,'changed'):
            self.w.scan('artist/release')
        with connect(self.path) as db:
            self.assertFalse(albums(db))

    def test_http(self):
        service = build(self.w, ('127.0.0.1',0))
        self.addCleanup(service.server_close)
        threading.Thread(target=service.serve_forever,daemon=True).start()
        self.addCleanup(service.shutdown)
        client = HTTPConnection(*service.server_address,timeout=3)
        self.addCleanup(client.close)
        def call(method, path, headers):
            client.request(method,path,'{}',headers)
            resp = client.getresponse()
            resp.read()
            return resp.status
        self.assertEqual(call('GET','/api/albums',{}),401)
        headers = {'Authorization':service.auth.decode()}
        for url in ['/','/static/app.js','/static/style.css','/static/favicon.svg','/api/albums']:
            self.assertEqual(call('GET',url,headers),200)
        self.assertEqual(call('POST','/api/scan',headers),403)
        headers.update({'X-Music-Audit':'1','Content-Type':'application/json'})
        self.assertEqual(call('POST','/api/scan',headers),202)

    def test_legacy_review_reopens(self):
        with connect(self.path) as db:
            db.execute("INSERT INTO decisions VALUES('Artist','Record','Hold','Pending')")
            save(db,'album',[result('one',['lossy'])],'legacy')
            self.assertEqual(albums(db)[0]['status'],'Hold')
            save(db,'album',[result('one',['integrity'])],'changed')
            self.assertEqual(albums(db)[0]['status'],'Open')

    @patch('app.analyze.analyze_album')
    def test_incomplete_retry(self, analyze):
        with connect(self.path) as db:
            save(db,'artist/release',[result('one',['lossy'])],'previous')
        analyze.return_value = [result(str(self.audio),['error'])]
        self.w.inventory(True)
        with self.assertRaisesRegex(ValueError,'Incomplete'):
            self.w.step()
        with connect(self.path) as db:
            self.assertEqual(details(db,1)['findings'],['lossy','error'])
        self.w.inventory(False)
        self.assertEqual(self.w.stats['total'],1)

    @patch.dict(os.environ, {'AUTH_ENABLED':'false'})
    def test_optional_tidarr(self):
        with build(self.w, ('127.0.0.1', 0)) as service:
            threading.Thread(target=service.serve_forever, daemon=True).start()
            try:
                for value, expected in [(None, ''), ('', ''), ('https://search.example.org/',
                                        'https://search.example.org/search/{query}')]:
                    with self.subTest(value=value), patch.dict(os.environ):
                        if value is None:
                            os.environ.pop('TIDARR_URL', None)
                        else:
                            os.environ['TIDARR_URL'] = value
                        client = HTTPConnection(*service.server_address, timeout=3)
                        try:
                            client.request('GET', '/api/albums')
                            self.assertEqual(json.load(client.getresponse())['tidarr'], expected)
                        finally:
                            client.close()
            finally:
                service.shutdown()

    @patch.dict(os.environ, {'AUTH_ENABLED':'false'})
    def test_closed_lan(self):
        with patch('app.server.password', side_effect=AssertionError('Password accessed')):
            service = build(self.w, ('127.0.0.1',0))
        self.addCleanup(service.server_close)
        threading.Thread(target=service.serve_forever,daemon=True).start()
        self.addCleanup(service.shutdown)
        client = HTTPConnection(*service.server_address,timeout=3)
        self.addCleanup(client.close)
        for url in ('/', '/api/albums','/static/favicon.svg'):
            client.request('GET',url)
            response = client.getresponse()
            self.assertEqual(response.status,200)
            self.assertIsNone(response.getheader('WWW-Authenticate'))
            response.read()
        client.request('POST','/api/scan','{}')
        self.assertEqual(client.getresponse().status,403)
        client.request('POST','/api/scan','{}',{'Content-Type':'application/json','X-Music-Audit':'1'})
        self.assertEqual(client.getresponse().status,202)

    @patch.dict(os.environ, {'AUTH_ENABLED':'typo'})
    def test_invalid_setting_keeps_auth(self):
        with build(self.w, ('127.0.0.1',0)) as service:
            self.assertTrue(service.auth)

    def queue_recent(self):
        os.utime(self.audio, (100,100))
        with connect(self.path) as db:
            save(db,'artist/release',[result('one',['lossy'])],'previous')
            review(db,1,'Hold','Check the replacement')
            self.w.enqueue(db,1)

    @patch('app.analyze.analyze_album')
    @patch('app.worker.time.time')
    def test_wait_restart_and_resume(self, clock, analyze):
        clock.return_value = 101
        self.queue_recent()
        self.w.step()
        self.w.step()
        self.assertEqual(self.w.stats['state'],'waiting')
        self.assertEqual(self.w.stats['done'],0)
        with connect(self.path) as db:
            self.w.enqueue(db,1)
            row = albums(db)[0]
            self.assertEqual((row['job'],row['retry_at']),('waiting',161))
            self.assertEqual(row['status'],'Hold')
            self.assertEqual(row['findings'],['lossy'])
        resumed = Worker(self.music,self.w.data)
        clock.return_value = 160
        resumed.step()
        analyze.assert_not_called()
        analyze.return_value = [result(str(self.audio),[])]
        clock.return_value = 161
        resumed.step()
        resumed.step()
        analyze.assert_called_once()
        self.assertEqual(resumed.stats['state'],'idle')
        with connect(self.path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM retries').fetchone()[0],0)
            self.assertEqual(details(db,1)['notes'],'Check the replacement')
            self.assertEqual(albums(db)[0]['findings'],[])

    @patch('app.analyze.analyze_album')
    @patch('app.worker.time.time')
    def test_ready_album_passes_waiting_album(self, clock, analyze):
        clock.return_value = 101
        self.queue_recent()
        other = self.music/'other'
        other.mkdir()
        audio = other/'two.flac'
        audio.write_bytes(b'synthetic')
        os.utime(audio,(1,1))
        self.w.inventory(False)
        analyze.return_value = [result(str(audio),[])]
        self.w.step()
        self.w.step()
        self.assertEqual(analyze.call_args.args[0],[str(audio)])
        self.assertEqual(self.w.stats['done'],1)
        self.w.cancel()
        with connect(self.path) as db:
            self.assertFalse(db.execute('SELECT * FROM retries').fetchall())
            self.assertEqual(albums(db)[0]['job'],'')

    @patch('app.analyze.analyze_album')
    @patch('app.worker.time.time')
    def test_continuing_transfer_is_bounded(self, clock, analyze):
        self.queue_recent()
        for attempt in range(11):
            clock.return_value = 101 + 60*attempt
            os.utime(self.audio,(1,clock.return_value-1))
            self.w.step()
        analyze.assert_not_called()
        self.assertEqual(self.w.stats['done'],1)
        with connect(self.path) as db:
            row = albums(db)[0]
            self.assertIn('error',row['findings'])
            self.assertIn('10 retries',row['notes'])
            self.assertFalse(row['job'])
            self.assertEqual(row['retry_at'],None)

    @patch('app.analyze.analyze_album')
    @patch('app.worker.time.time')
    def test_mid_scan_replacement_defers(self, clock, analyze):
        clock.return_value = 500
        self.queue_recent()
        def change(*args):
            self.audio.write_bytes(b'new')
            os.utime(self.audio,(1,1))
            return [result(str(self.audio),[])]
        analyze.side_effect=change
        self.w.step()
        with connect(self.path) as db:
            self.assertEqual(albums(db)[0]['job'],'waiting')
            self.assertEqual(details(db,1)['findings'],['lossy'])
        self.audio.write_bytes(b'another version')
        os.utime(self.audio,(1,1))
        clock.return_value = 560
        self.w.step()
        analyze.assert_called_once()
        with connect(self.path) as db:
            self.assertEqual(albums(db)[0]['retry_at'],620)

    def test_renamed_album_waits_but_access_denial_fails(self):
        self.queue_recent()
        self.folder.rename(self.folder.with_name('in-transfer'))
        self.w.step()
        with connect(self.path) as db:
            self.assertEqual(albums(db)[0]['job'],'waiting')
            db.execute('UPDATE retries SET due=0')
        with patch('app.worker.files', side_effect=PermissionError('Read denied')):
            with self.assertRaises(PermissionError):
                self.w.step()
        with connect(self.path) as db:
            row = albums(db)[0]
            self.assertIn('error',row['findings'])
            self.assertIn('Read denied', row['notes'])
            self.assertIsNone(row['retry_at'])

    @patch('app.analyze.analyze_album')
    def test_archive_and_restore(self, analyze):
        self.queue_recent()
        self.w.cancel()
        self.w.cancelled.clear()
        other = self.music/'other'
        other.mkdir()
        (other/'two.flac').write_bytes(b'other')
        from app.worker import fingerprint
        with connect(self.path) as db:
            save(db, 'other', [result('two', [])], fingerprint([other/'two.flac']))
            db.execute("UPDATE albums SET stamp=? WHERE id=1", (fingerprint([self.audio]),))
            db.execute("INSERT INTO failures VALUES('artist/release','Old failure')")
        self.audio.unlink()
        (self.folder/'folder.jpg').touch()
        self.w.inventory(False)
        for _ in range(10):
            self.w.step()
            with connect(self.path) as db:
                self.assertEqual(len(albums(db)), 2)
                db.execute('UPDATE retries SET due=0')
        self.w.step()
        analyze.assert_not_called()
        with connect(self.path) as db:
            self.assertEqual([r['folder'] for r in albums(db)], ['other'])
            self.assertEqual(details(db, 1)['notes'], 'Check the replacement')
            self.assertFalse(db.execute('SELECT * FROM retries').fetchall())
        self.w.inventory(False)
        self.assertEqual(self.w.stats['total'], 0)
        self.audio.write_bytes(b'synthetic')
        os.utime(self.audio, (100,100))
        analyze.return_value = [result(str(self.audio), ['lossy'])]
        self.w.inventory(False)
        self.w.step()
        with connect(self.path) as db:
            self.assertEqual(len(albums(db)), 2)
            self.assertEqual(details(db, 1)['notes'], 'Check the replacement')
            self.assertFalse(db.execute('SELECT * FROM removed').fetchall())

    def test_missing_mount_or_many_missing_never_archives(self):
        self.queue_recent()
        self.audio.unlink()
        with self.assertRaises(ValueError):
            self.w.inventory(False)
        self.assertFalse(self.w.can_archive('artist/release'))
        with connect(self.path) as db:
            for name in ('gone', 'also-gone', 'another'):
                save(db, name, [result('one', [])], 'x')
        (self.music/'another').mkdir()
        (self.music/'another'/'keep.flac').touch()
        self.assertFalse(self.w.can_archive('artist/release'))
        self.music.rename(self.music.with_name('offline'))
        self.assertFalse(self.w.can_archive('artist/release'))
