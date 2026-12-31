"""Loudness decisions, read-only backfill and cached reclassification."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import analyze, storage
from app.level_rules import add_context, classify
from app.levels import summarize
from app.policy import DEFAULTS, LEVEL_LIMITS, edit_view, policy, validate, views


def track(i, **overrides):
    metrics = dict(seconds=150, lufs=-22, peak=-10, sample=-11, plr=12, lra=3, lr=0,
                   vinyl=0, rpm=None, resonance=None, edge_db=-44,
                   _blocks=dict(m=[-22], s=[-22], rms=[.001, .001]))
    metrics.update(overrides)
    return dict(path=f'Album/{i}.flac', format='flac', artist='Band', album='Album',
                bits=16, rate=44100, findings=[], levels=metrics)


def flags(rows):
    album = summarize([t['levels'] for t in rows])
    classify(rows, album, DEFAULTS)
    return {code for t in rows for code in t['findings']}


class LevelRules(unittest.TestCase):
    def test_track_quorum(self):
        rows = [track(i) for i in range(2)] + [track(2, seconds=59)]
        self.assertEqual(flags(rows), set())
        rows.append(track(3))
        self.assertEqual(flags(rows), {'attenuation'})
        self.assertFalse(rows[2]['findings'])
        rows.extend(track(i, lufs=-18) for i in range(4, 7))
        self.assertEqual(flags(rows), set())
        rows.pop()
        self.assertEqual(flags(rows), {'attenuation'})

    def test_channel_direction_and_rotation_consensus(self):
        rows = [track(i, peak=-1, lr=5 if i % 2 else -5, rpm=33.3, vinyl=90) for i in range(4)]
        self.assertEqual(flags(rows), {'vinyl', 'quiet_dynamic'})
        rows[0]['levels'].update(rpm=45, lr=6)
        rows[1]['levels']['rpm'] = 45
        self.assertEqual(flags(rows), {'vinyl_possible', 'quiet_dynamic', 'imbalance'})
        for row in rows:
            row['accuraterip'] = 'Verified'
            row['levels'].update(rpm=45, lr=None)
        self.assertEqual(flags(rows), {'vinyl_possible', 'quiet_verified'})

    def test_context_handles_ties_and_missing(self):
        rows = [track(i, lufs=value) for i, value in enumerate([-14, -14, -21, None])]
        rows[2]['artist'] = 'Other'
        add_context(rows)
        self.assertEqual(rows[0]['levels']['percentile'], 75)
        self.assertEqual(rows[2]['levels']['artist_median'], -21)
        self.assertEqual(rows[2]['levels']['library_median'], -14)
        self.assertNotIn('percentile', rows[3]['levels'])

    def test_no_partial_album_if_measurement_fails(self):
        rows = [dict(track(i), disc=1, evidence={}, integrity='Pass', verdict='Skipped') for i in range(2)]
        result = rows[0]['levels']
        for row in rows:
            del row['levels']
        with (patch.object(analyze, '_inspect', side_effect=rows),
              patch.object(analyze, '_verify_disc'), patch.object(analyze, '_spectrum'),
              patch('app.levels.measure', side_effect=[result, ValueError('/sensitive/path')])):
            checked = analyze.analyze_album([r['path'] for r in rows], 1, False)
        self.assertIn('error', checked[1]['findings'])
        self.assertFalse(any('levels' in r for r in checked))
        self.assertNotIn('sensitive', json.dumps(checked))


class CachedLevels(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'audit.sqlite'
        storage.setup(path)
        self.db = self.enterContext(storage.connect(path))

    def test_manual_review_preserved_for_informational_import(self):
        rows = [track(i, peak=-1) for i in range(3)]
        metrics = {r['path']: r.pop('levels') for r in rows}
        storage.save(self.db, 'Album', rows, 'stamp')
        storage.review(self.db, 1, 'Hold', 'Keep this pressing')
        self.assertEqual(storage.import_levels(self.db, 'Album', metrics, 'stamp'), 'updated')
        details = storage.details(self.db, 1)
        self.assertEqual(details['status'], 'Hold')
        self.assertEqual(details['notes'], 'Keep this pressing')
        self.assertEqual(details['findings'], ['quiet_dynamic'])
        self.assertNotIn('_blocks', json.dumps(details))
        self.assertEqual(storage.import_levels(self.db, 'Album', metrics, 'stamp'), 'unchanged')
        metrics[rows[1]['path']]['lr'] = float('nan')
        with self.assertRaises(ValueError):
            storage.import_levels(self.db, 'Album', metrics, 'stamp')
        self.assertEqual(details, storage.details(self.db, 1))

    def test_preview_catches_finding_changes_and_stale_reviews(self):
        storage.save(self.db, 'Album', [track(i) for i in range(3)], 'stamp')
        self.assertEqual(storage.details(self.db, 1)['findings'], ['attenuation'])
        body = dict(settings=dict(DEFAULTS, low_peak=-12))
        preview = storage.update_policy(self.db, dict(body, preview=True))
        self.assertEqual(preview['changes'], [{'from': 'Open', 'to': 'Open', 'count': 1}])
        storage.update_policy(self.db, dict(body, apply=True, token=preview['token']))
        details = storage.details(self.db, 1)
        self.assertEqual(details['findings'], ['quiet'])
        self.assertEqual(details['history'][0]['findings'], ['attenuation'])
        self.assertTrue(all(t['findings'] == ['quiet'] for t in details['tracks']))
        body = dict(settings=dict(DEFAULTS, quiet_lufs=-25))
        preview = storage.update_policy(self.db, dict(body, preview=True))
        storage.review(self.db, 1, 'Hold', 'Wait')
        with self.assertRaises(ValueError):
            storage.update_policy(self.db, dict(body, apply=True, token=preview['token']))
        self.assertEqual(storage.update_policy(self.db, dict(body, preview=True))['count'], 0)
        self.assertEqual(storage.update_policy(self.db, dict(body, preview=True, override=True))['count'], 1)

    def test_repeated_scan_preserves_review_and_raw_measurements(self):
        rows = [track(i) for i in range(3)]
        storage.save(self.db, 'Album', rows, 'stamp')
        storage.review(self.db, 1, 'Accepted', 'Verified')
        storage.save(self.db, 'Album', rows, 'stamp')
        details = storage.details(self.db, 1)
        self.assertEqual(details['status'], 'Accepted')
        self.assertEqual(details['notes'], 'Verified')
        self.assertIn('_blocks', rows[0]['levels'])
        self.assertNotIn('_blocks', json.dumps(details))

    def test_legacy_settings_and_saved_filters(self):
        old = {k: v for k, v in DEFAULTS.items() if k not in LEVEL_LIMITS}
        old['accept'] = ['lossy']
        self.db.execute("INSERT INTO settings VALUES('policy',?)", (json.dumps(old),))
        loaded = policy(self.db)
        validate(loaded)
        self.assertIn('lossy', loaded['accept'])
        self.assertNotIn('diagnostic', loaded['accept'])
        with self.assertRaises(ValueError):
            validate(dict(loaded, vinyl_possible=90, vinyl_probable=60))
        query = dict(min_lufs='-27', max_lufs='-20', sort='quietest', codes=['quiet'])
        edit_view(self.db, dict(name='Quiet albums', query=query))
        self.assertEqual(views(self.db)[0]['query'], query)
