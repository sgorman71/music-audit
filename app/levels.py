"""Single-decode, read-only level and subsonic measurements for the Mac and NAS."""
import math
import re
import statistics
import subprocess
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks

VERSION = 1
RATE = 200
# ametadata emits momentary and short-term block loudness every 100 ms.
# Measure before downsampling. Only the rotation analysis uses 200 Hz PCM.
FILTER = ("ebur128=metadata=1:peak=true:framelog=verbose,ametadata=print,"
          "astats=measure_perchannel=RMS_level+Peak_level:measure_overall=none,"
          f"aresample={RATE}")


def _num(value):
    return round(float(value), 2) if value is not None and math.isfinite(value) else None


def _levels(momentary, short):
    """BS.1770 integrated and EBU LRA from pooled blocks, never a mean of track LUFS."""
    def gated(blocks, offset):
        values = np.asarray(blocks)
        values = values[values >= -70]
        if values.size:
            threshold = 10 * np.log10(np.mean(10 ** (values / 10))) - offset
            return values[values >= threshold]
        return values

    m = gated(momentary, 10)
    s = gated(short, 20)
    loudness = 10 * np.log10(np.mean(10 ** (m / 10))) if m.size else None
    lra = np.diff(np.percentile(s, [10, 95]))[0] if s.size else None
    return _num(loudness), _num(lra)


def _rotation(stereo):
    """Look for multiple narrow side-channel peaks sharing one LP/45 period.

    Score measures evidence strength, not probability. Repeating music, room
    vibrations and vinyl-derived masters can produce similar patterns.
    """
    empty = dict(vinyl=0, rpm=None, resonance=None)
    if len(stereo) < 60 * RATE:
        return empty
    side = stereo[:, 0] - stereo[:, 1]
    n = len(side)
    fft_size = max(200000, n)
    amplitude = np.abs(np.fft.rfft(side * np.hanning(n), fft_size)) * (2 / n)
    hz = RATE / fft_size
    band = amplitude[:int(15 / hz)]
    peaks = find_peaks(band, distance=max(1, int(.12 / hz)))[0]
    peaks = peaks[peaks * hz > 2]
    floor = max(10 ** (-110 / 20), 2.5 * np.median(band[round(2/hz):]))
    peaks = peaks[band[peaks] > floor]
    if len(peaks) < 4:
        return empty
    freqs = peaks[np.argsort(band[peaks])[-8:][::-1]] * hz
    best = empty
    for nominal in (100 / 3, 45):
        orders = np.round(freqs / (nominal / 60))
        for fundamental in freqs / orders:
            if abs(60 * fundamental / nominal - 1) > .025:
                continue
            hits = np.abs(freqs - fundamental * orders) <= .018
            if hits.sum() < 4:
                continue
            fitted = np.median(freqs[hits] / orders[hits])
            hits = np.abs(freqs - fitted * orders) <= .018
            count = int(hits.sum())
            if count < 4 or len(set(orders[hits] % 2)) < 2:
                continue
            resonance = freqs[hits & (freqs >= 7) & (freqs <= 12)]
            score = min(100, 10 * count + (15 if resonance.size else 5) + (5 if hits[0] else 0))
            if score > best["vinyl"]:
                best = dict(vinyl=score, rpm=_num(60 * fitted),
                            resonance=_num(resonance[0]) if resonance.size else None)
    return best


def _balance(rms):
    if len(rms) != 2 or min(rms) <= 0:
        return None
    return _num(10 * math.log10(rms[0] / rms[1]))


def measure(path):
    """Return JSON-compatible measurements. Keep _blocks only until summarize()."""
    args = ["ffmpeg", "-nostdin", "-nostats", "-hide_banner", "-xerror",
            "-protocol_whitelist", "file", "-threads", "1", "-filter_threads", "1",
            "-i", str(Path(path).absolute()), "-map", "0:a:0", "-af", FILTER,
            "-ac", "2", "-f", "f32le", "-"]
    result = subprocess.run(args, capture_output=True, timeout=900)
    if result.returncode or not result.stdout:
        raise ValueError("FFmpeg could not decode the complete audio stream")
    stereo = np.frombuffer(result.stdout, dtype="<f4").reshape(-1, 2)
    log = result.stderr

    def values(pattern):
        return [float(x) for x in re.findall(pattern, log)]

    m = values(rb"lavfi\.r128\.M=([-0-9.]+)")
    s = values(rb"lavfi\.r128\.S=([-0-9.]+)")
    samples = values(rb"Peak level dB: ([-0-9.inf]+)")
    peaks = values(rb"Peak:\s+([-0-9.inf]+) dBFS")
    channels = values(rb"RMS level dB: ([-0-9.inf]+)")
    if not samples or not peaks or not channels or (len(stereo) >= RATE and not m):
        raise ValueError("Incomplete FFmpeg level measurements")
    rms = [10 ** (v / 10) for v in channels]
    sample = _num(max(samples))
    peak = _num(max(max(samples), peaks[-1]))
    # Discard unfilled startup windows. Sample short-term windows once per second.
    momentary = [v for v in m[3:] if v >= -70]
    short = [v for v in s[29::10] if v >= -70]
    lufs, lra = _levels(momentary, short)
    edge = [v for v in (m[3:4] + m[-1:]) if v > -100]
    edge_db = _num(min(edge)) if edge else None
    return dict(seconds=_num(len(stereo) / RATE), lufs=lufs, peak=peak, sample=sample,
                plr=_num(peak-lufs) if lufs is not None and peak is not None else None,
                lra=lra, lr=_balance(rms), edge_db=edge_db, **_rotation(stereo),
                _blocks=dict(m=momentary, s=short, rms=rms))


def summarize(tracks):
    """Combine complete tracks. Short tracks contribute audio but not outlier votes."""
    if not tracks:
        raise ValueError("No tracks")
    eligible = [t for t in tracks if t["seconds"] >= 60 and t["lufs"] is not None]
    def median(key, rows):
        values = [t[key] for t in rows if t[key] is not None]
        return _num(statistics.median(values)) if values else None

    def blocks(key):
        return [v for t in tracks for v in t["_blocks"][key]]

    lufs, lra = _levels(blocks("m"), blocks("s"))
    peak = max((t["peak"] for t in tracks if t["peak"] is not None), default=None)
    sample = max((t["sample"] for t in tracks if t["sample"] is not None), default=None)
    rms = [sum(t["seconds"] * t["_blocks"]["rms"][i] for t in tracks
               if len(t["_blocks"]["rms"]) == 2) for i in (0, 1)]
    groups = [[t for t in eligible if t["rpm"] and abs(t["rpm"] - rpm) < 2]
              for rpm in (100 / 3, 45)]
    votes = max(groups, key=len)
    score = 0
    if len(votes) >= 3 and len(votes) >= .6 * len(eligible):
        score = round(statistics.median(t["vinyl"] for t in votes))
    elif len(votes) >= 2 and len(votes) >= .3 * len(eligible):
        score = 50
    return dict(seconds=_num(sum(t["seconds"] for t in tracks)), lufs=lufs, peak=peak,
                sample=sample, plr=_num(peak-lufs) if peak is not None and lufs is not None else None,
                lra=lra, lr=_balance(rms), edge_db=median("edge_db", eligible),
                vinyl=score, vinyl_tracks=len(votes), eligible=len(eligible),
                rpm=median("rpm", votes), resonance=median("resonance", votes),
                med_lufs=median("lufs", eligible), med_peak=median("peak", eligible))
