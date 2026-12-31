"""Exercise the offline exchange with real fingerprints and an isolated database."""
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.storage import connect, details, review, save
from app.worker import Worker, files, fingerprint


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1]/'scripts'/name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


scan = load_script('scan-levels.py')
merge = load_script('import-levels.py')


def mock_measure(_):
    return dict(seconds=100, lufs=-24, peak=-12, sample=-13, plr=12, lra=0, lr=0,
                edge_db=-35, vinyl=0, rpm=None, resonance=None,
                _blocks=dict(m=[-24], s=[-24], rms=[0.01,0.01]))


class TransferTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root = base/'music'
        self.folder = 'Band/Café'
        directory = self.root / self.folder
        directory.mkdir(parents=True)
        self.worker = Worker(self.root, base/'state')
        self.cache = base/'checkpoint.sqlite'
        self.out = base/'levels.jsonl'
        for i in range(3):
            p = directory/f'{i}.flac'
            p.write_bytes(b'content')
            os.utime(p, ns=(1234567899,1234567899))
        self.folder, = scan.inventory(self.root)
        paths = files(self.root, self.folder)
        rows = [dict(path=str(p.relative_to(self.root)),artist='Band',album='Record',format='flac',
                     rate=44100,bits=16,findings=['diagnostic']) for p in paths]
        with connect(self.worker.path) as db:
            save(db,self.folder,rows,fingerprint(paths))
            review(db,1,'Hold','My note')
        with patch.object(scan.levels,'measure',side_effect=mock_measure) as measure:
            for _ in range(2):
                self.assertEqual(scan.scan(self.root,[self.folder],self.cache,self.out,2),0)
            self.assertEqual(measure.call_count,3)

    def test_exchange(self):
        with self.assertRaises(ValueError):
            merge.load(self.out,'wrong')
        data = json.loads(self.out.read_text())
        data['folder']='Band/Cafe\u0301'
        for entry in data['files']:
            entry[2] = entry[2] // 100 * 100
        self.out.write_text(json.dumps(data))
        records = merge.load(self.out, hashlib.sha256(self.out.read_bytes()).hexdigest())
        def run(apply):
            return list(merge.transfer(self.worker.path,self.root,records,apply).values())
        self.assertEqual(run(False),['reopened'])
        with connect(self.worker.path) as db:
            prior = details(db,1)
            self.assertEqual(prior['status'],'Hold')
        self.assertEqual(run(True),['reopened'])
        backup, = self.worker.data.glob('audit-before-levels-*.sqlite')
        with connect(backup) as db:
            self.assertEqual(details(db,1),prior)
        self.assertEqual(run(True),['unchanged'])
        with connect(self.worker.path) as db:
            row = details(db,1)
            self.assertEqual(row['notes'],'My note')
            self.assertEqual(row['scanned'],prior['scanned'])
            self.assertEqual(row['status'],'Open')
            self.assertEqual(row['levels']['lufs'],-24)
            self.assertIn('diagnostic',row['findings'])
            self.assertIn('attenuation',row['findings'])
            self.assertNotIn('_blocks',row['tracks'][0]['levels'])
        (self.root/self.folder/'0.flac').write_bytes(b'changed track')
        self.assertEqual(run(False),['skipped'])

    def test_reject_bad_export(self):
        data = json.loads(self.out.read_text())
        for broken in [dict(folder='../outside'),dict(tracks=[]),dict(version=-1),
                       dict(album=dict(data['album'],vinyl=999))]:
            self.out.write_text(json.dumps(data|broken))
            with self.assertRaises(ValueError):
                merge.load(self.out)
        with self.assertRaises(ValueError):
            scan.scan(self.root,[self.folder],self.cache,self.root/'export',2)
