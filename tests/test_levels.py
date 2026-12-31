"""Synthetic fixtures only. No music files or NAS access are required."""
import json
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from app.levels import RATE, _levels, _rotation, measure, summarize


class LevelTests(unittest.TestCase):
    def fixture(self, stereo, rate=44100):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "test.wav"
        with wave.open(str(path), "wb") as output:
            output.setnchannels(stereo.shape[1])
            output.setsampwidth(2)
            output.setframerate(rate)
            output.writeframes((32767 * stereo).astype("<i2").tobytes())
        return path

    def test_measure_once_and_preserve_source(self):
        tone = .5 * np.sin(2 * np.pi * 1000 * np.arange(44100 * 6) / 44100)
        path = self.fixture(np.column_stack([tone, tone / 2]))
        before = path.read_bytes()
        result = measure(path)
        self.assertEqual(before, path.read_bytes())
        self.assertAlmostEqual(result["seconds"], 6, places=2)
        self.assertAlmostEqual(result["lr"], 6.02, delta=.02)
        self.assertAlmostEqual(result["sample"], -6.02, delta=.02)
        self.assertAlmostEqual(result["peak"], -6.02, delta=.1)
        self.assertAlmostEqual(result["lufs"], -8.05, delta=.12)
        self.assertAlmostEqual(result["lra"], 0, delta=.1)
        self.assertEqual(result["vinyl"], 0)
        self.assertEqual(summarize([result])["eligible"], 0)

    def test_silence(self):
        path = self.fixture(np.zeros((44100 * 4, 1)))
        track = measure(path)
        album = summarize([track])
        self.assertIsNone(album["lufs"])
        self.assertIsNone(album["lr"])
        self.assertIsNone(album["peak"])
        json.dumps([track, album], allow_nan=False)

    def test_energy_weighted_album_and_gates(self):
        self.assertEqual(_levels([-18] + [-30] * 3, [])[0], -23.27)
        self.assertEqual(_levels([-100, -15, -49], [-20, -20]), (-15, 0))

    def rotation(self, hz):
        t = np.arange(90 * RATE) / RATE
        y = sum(.005 * np.cos(2 * np.pi * f * t) for f in hz)
        return _rotation(np.column_stack([y, -y]))

    def test_rotation_patterns(self):
        for rpm in [33.7, 45]:
            result = self.rotation([n * rpm / 60 for n in range(10, 18)])
            self.assertAlmostEqual(result["rpm"], rpm, delta=.02)
            self.assertGreaterEqual(result["vinyl"], 80)
        self.assertEqual(self.rotation([9.5, 10.1, 10.7])["vinyl"], 0)
        self.assertEqual(self.rotation([2.16, 3.08, 4.85, 6.09, 9.95, 10.6])["vinyl"], 0)

    def test_pilot_spectral_fingerprints(self):
        # Only measured subsonic peak locations. Recreate a synthetic
        # spectrum to test sensitivity independently of source audio.
        original = [10.114, 10.676, 9.552, 11.237, 11.798, 7.303, 8.428, 8.990]
        replacement = [3.529, 3.209, 5.133, 3.850, 6.738, 4.171, 6.096, 2.888]
        self.assertGreaterEqual(self.rotation(original)["vinyl"], 80)
        self.assertEqual(self.rotation(replacement)["vinyl"], 0)

    def test_album_votes(self):
        base = measure(self.fixture(np.zeros((44100 * 4, 1))))
        track = dict(base, seconds=90, lufs=-14, peak=-2,
                     _blocks=dict(m=[-14], s=[-14], rms=[.1, .1]))
        hit = dict(track, rpm=33.5, vinyl=95, resonance=10)
        album = summarize([hit, hit, hit, track, track])
        self.assertEqual(album["vinyl"], 95)
        self.assertEqual(album["vinyl_tracks"], 3)
        self.assertEqual(album["plr"], 12)
        self.assertEqual(summarize([hit, track, track])["vinyl"], 0)
        self.assertLess(summarize([hit, hit, dict(hit, rpm=45)])["vinyl"], 80)
