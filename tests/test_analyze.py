"""Synthetic evidence and deterministic no-network checks for audio analysis."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import analyze


def track(number):
    return dict(path=f"/music/{number}.flac", format="flac", integrity="Pass",
                bits=16, rate=44100, duration=60, track=number, findings=[],
                evidence=dict(total=2, channels=2, media="CD", audio_md5=str(number)))


class DiscTests(unittest.TestCase):
    yes = "AccurateRip: 12345678 (ARv2), confidence 14, response 3\n"
    no = "AccurateRip: abcdef01 (ARv2) - no match!\n"

    def test_ar_results(self):
        for raw, status in [
            (self.yes * 2, "Verified"), (self.no * 2, "Complete mismatch"),
            (self.yes + self.no, "Partial mismatch"),
            (self.no + "AccurateRip: no checksums", "Missing checksums"),
            ("Could not find disc in AccurateRip database.", "No entry"),
            (self.yes, "Lookup error"),
        ]:
            with self.subTest(status=status):
                self.assertEqual(analyze._parse_ar(raw, 2)[0], status)

    @patch.dict(os.environ, ACCURATERIP_ENABLED="true")
    @patch("app.analyze._run")
    def test_cache_by_audio_revision_and_partial_match(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, self.yes + self.no, "")
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, DATA_ROOT=tmp):
            rows = [track(2), track(1)]
            analyze._verify_disc(rows)
            self.assertEqual(run.call_args.args[0][-2:], ["/music/1.flac", "/music/2.flac"])
            self.assertEqual(rows[0]["findings"], [])
            self.assertEqual(rows[1]["findings"], ["partial_ar"])
            analyze._verify_disc(rows)
            self.assertTrue(rows[0]["evidence"]["cached"])
            rows[1]["evidence"]["audio_md5"] = "new"
            analyze._verify_disc(rows)
            self.assertEqual(run.call_count, 2)

    @patch("app.analyze._ar_lookup")
    def test_ineligible(self, lookup):
        for rows in ([track(2)], [track(1), dict(track(2), bits=24)],
                     [track(1), dict(track(2), integrity="Failed")],
                     [track(1), dict(track(2), format="mp3")]):
            analyze._verify_disc(rows)
            self.assertTrue(rows[0]["evidence"]["eligibility"])
        lookup.assert_not_called()


class AnalysisTests(unittest.TestCase):
    @patch("app.analyze._metadata")
    @patch("app.analyze._run")
    def test_warning_vs_decode_failure(self, run, metadata):
        bad = subprocess.CompletedProcess([], 1, "", "warning")
        good = subprocess.CompletedProcess([], 0, "", "")
        run.side_effect = [bad, good, bad, bad, FileNotFoundError("tool missing")]
        self.assertEqual(analyze._inspect("/music/test.flac")["integrity"], "Warning")
        self.assertEqual(analyze._inspect("/music/test.flac")["findings"], ["integrity"])
        self.assertEqual(analyze._inspect("/music/test.mp3")["findings"], ["error"])

    @patch("app.analyze._run")
    def test_two_pass_spectral_and_optional_ml(self, run):
        def detective(args, seconds):
            report = Path(args[args.index("--output") + 1])
            report.write_text(json.dumps({"results": [
                {"filepath": args[-1], "verdict": "SUSPICIOUS", "is_upsampled": True,
                 "hires_verdict": "PADDED_DEPTH"},
            ]}))
            return subprocess.CompletedProcess([], 0, "", "")

        row = track(1)
        run.side_effect = detective
        for duration in (30, 120):
            analyze._spectrum([row], duration, 1)
        self.assertIn("upsampled", row["findings"])
        self.assertNotIn("padded", row["findings"])
        self.assertEqual(row["evidence"]["extended"]["verdict"], "SUSPICIOUS")
        analyze._classify([row], False)
        self.assertEqual(row["findings"].count("uncertain"), 1)
        self.assertNotIn("lossy", row["findings"])
        self.assertEqual(run.call_count, 2)

    @patch.dict(os.environ, ML_PYTHON="/opt/ml/bin/python")
    @patch("app.analyze._run")
    def test_strong_requires_stable_non_abstaining_ml_and_repeated_flag(self, run):
        cnn = dict(p_cal=0.98, n_windows=3, spread=0.02, abstained=False)
        for update, verdict, expected in [
            ({}, "FAKE_CERTAIN", "lossy"), ({"spread": 0.3}, "FAKE_CERTAIN", "uncertain"),
            ({"abstained": True}, "SUSPICIOUS", "uncertain"), ({}, "AUTHENTIC", "uncertain"),
            ({"p_cal": 0.12}, "SUSPICIOUS", "uncertain"),
        ]:
            with self.subTest(update=update, verdict=verdict):
                row = track(1)
                row["evidence"]["extended"] = {"verdict": verdict}
                output = json.dumps({row["path"]: cnn | update})
                run.return_value = subprocess.CompletedProcess([], 0, output, "")
                analyze._classify([row], True)
                self.assertEqual(row["findings"], [expected])

    @patch("app.analyze._run", side_effect=FileNotFoundError("tool missing"))
    def test_missing_detector(self, run):
        row = track(1)
        analyze._spectrum([row], 30, 2)
        self.assertEqual(row["findings"], ["error"])
        self.assertEqual(row["verdict"], "Unavailable")

    def test_absent_inputs(self):
        self.assertEqual(analyze.analyze_album([], 1, False), [])
