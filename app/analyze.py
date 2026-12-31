"""Read-only analysis of a stable album snapshot. The caller verifies revisions."""

import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SUSPECT = {"FAKE_CERTAIN", "SUSPICIOUS"}
PASSING = {"Pass", "Warning"}


def _flag(row, code):
    if code not in row["findings"]:
        row["findings"].append(code)


def _metadata(row):
    import mutagen

    audio = mutagen.File(row["path"], easy=True)
    info = audio.info

    def tag(key):
        return str((audio.get(key) or [""])[0])

    def index(key):
        value, _, total = tag(key + "number").partition("/")
        total = tag(key + "total") or tag("total" + key + "s") or total
        return [int(re.match(r"\s*(\d*)", part)[1] or 0) for part in (value, total)]

    track, total = index("track")
    disc, discs = index("disc")
    row.update(artist=tag("albumartist") or tag("artist"), album=tag("album"),
               title=tag("title") or row["title"], track=track, disc=disc or 1,
               bits=getattr(info, "bits_per_sample", 0), rate=info.sample_rate,
               duration=round(info.length, 3))
    details = row["evidence"]
    details.update(total=total, discs=discs, channels=info.channels, media=tag("media"),
                   year=tag("date")[:4])
    if getattr(info, "md5_signature", 0):
        details["audio_md5"] = f"{info.md5_signature:032x}"


def _run(args, seconds=300):
    return subprocess.run(args, capture_output=True, text=True, errors="replace",
                          timeout=seconds, stdin=subprocess.DEVNULL)


def _zero_padded(path):
    """Check the actual low eight bits of every non-silent 24-bit FLAC sample."""
    import soundfile

    nonzero = False
    with soundfile.SoundFile(path) as audio:
        for block in audio.blocks(blocksize=131072, dtype="int32"):
            # libsndfile returns 24-bit samples left aligned in signed int32.
            if (block & 0xFF00).any():
                return False
            nonzero = nonzero or bool(block.any())
    return True if nonzero else None


def _inspect(path):
    row = dict(path=path, artist="", album="", title=Path(path).stem, track=0,
               disc=1, bits=0, rate=0, duration=0, format=Path(path).suffix[1:].lower(),
               integrity="Unavailable", verdict="Skipped", accuraterip="Ineligible",
               findings=[], evidence={})
    details = row["evidence"]
    flac = row["format"] == "flac"
    try:
        _metadata(row)
    except Exception as exc:
        # Some valid streams have no Mutagen parser. Still attempt full decoding.
        details["metadata_error"] = str(exc)[:300]
        _flag(row, "error")
    args = ["flac", "-wst", path] if flac else [
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
        "-i", path, "-map", "0:a", "-f", "null", "-"]
    try:
        result = _run(args)
        msg = result.stderr.strip()
        details["message"] = msg[:1000]
        if re.search(r"I/O error|input/output error|permission denied|no such file|error opening", msg, re.I):
            _flag(row, "error")
        elif result.returncode and (not flac or _run(["flac", "-st", path]).returncode):
            row["integrity"] = "Failed"
            _flag(row, "integrity")
        elif result.returncode or msg:
            row["integrity"] = "Warning"
            _flag(row, "diagnostic")
        else:
            row["integrity"] = "Pass"
        if flac and row["bits"] == 24 and row["integrity"] in PASSING:
            details["zero_padded"] = _zero_padded(path)
            if details["zero_padded"]:
                _flag(row, "padded")
    except (OSError, subprocess.TimeoutExpired, RuntimeError, ImportError) as exc:
        details["analysis_error"] = str(exc)[:300]
        _flag(row, "error")
    return row


def _spectrum(rows, seconds, workers):
    if not rows:
        return
    key = "spectrum" if seconds == 30 else "extended"
    error = "Missing analysis result"
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "result.json"
        args = ["flac-detective", "--no-cache", "--no-update-check", "--workers", str(workers),
                "--sample-duration", str(seconds), "--work-dir", tmp,
                "--format", "json", "--output", str(target), *(r["path"] for r in rows)]
        try:
            proc = _run(args, 300 + 120 * math.ceil(len(rows) / workers))
            if target.exists():
                data = json.loads(target.read_text())
                for result in data["results"]:
                    result["version"] = data.get("scan_info", {}).get("analyzer_version")
                    results[result.pop("filepath")] = result
            elif proc.returncode:
                error = f"FLAC Detective failed with code {proc.returncode}"
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
            error = str(exc)[:300]
    for row in rows:
        result = results.get(row["path"], {"error": error})
        row["evidence"][key] = result
        verdict = result.get("verdict", "Unavailable")
        if seconds == 30:
            row["verdict"] = verdict
        if result.get("md5_check") == "mismatch":
            row["integrity"] = "Failed"
            _flag(row, "integrity")
        if verdict == "Unavailable" or any(result.get(k) for k in (
                "partial_analysis", "is_partial_analysis", "is_corrupted", "reading_issues")):
            _flag(row, "error")
        if result.get("is_upsampled") or result.get("hires_verdict") == "UPSAMPLED":
            _flag(row, "upsampled")
        if result.get("hires_verdict") == "PADDED_DEPTH" and not row["evidence"].get("zero_padded"):
            _flag(row, "uncertain")
        if verdict in {"WARNING", "NOT_ASSESSED"} or any(result.get(k) for k in (
                "has_clipping", "has_silence_issue", "has_dc_offset", "duration_mismatch")):
            _flag(row, "diagnostic")


def _cnn_batch(paths):
    """Called only in a separate ML environment to keep spectral scores independent."""
    import torch
    from flac_detective.analysis.new_scoring.rules.ml_classifier import (
        infer_file_probability, is_calibrated, _load_model,
    )

    torch.set_num_threads(1)
    if _load_model() is None or not is_calibrated():
        raise RuntimeError("Calibrated CNN model unavailable")
    results = {}
    for path in paths:
        try:
            results[path] = infer_file_probability(Path(path)) or {"error": "No CNN result"}
        except Exception as exc:
            results[path] = {"error": str(exc)[:300]}
    print(json.dumps(results, allow_nan=False))


def _classify(rows, ml, settings=None):
    if settings is None:
        from .policy import DEFAULTS
        settings = DEFAULTS
    if not rows:
        return
    python = os.environ.get("ML_PYTHON")
    scores = {}
    error = "ML_PYTHON not configured"
    if ml and python:
        try:
            proc = _run([python, __file__, "--cnn", *(r["path"] for r in rows)], 180 + 60 * len(rows))
            if proc.returncode == 0 and proc.stdout.strip():
                scores = json.loads(proc.stdout.strip().splitlines()[-1])
                error = "Missing CNN result"
            else:
                error = "CNN failed: " + proc.stderr.strip()[-300:]
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            error = str(exc)[:300]
    for row in rows:
        details = row["evidence"]
        cnn = scores.get(row["path"], {"error": error}) if ml else {"status": "Disabled"}
        details["cnn"] = cnn
        if cnn.get("error"):
            _flag(row, "error")
        repeat = details["extended"].get("verdict") in SUSPECT
        strong = (repeat and not cnn.get("abstained", True)
                  and cnn.get("n_windows", 0) >= settings["windows"]
                  and cnn.get("spread", 1) < settings["spread"]
                  and cnn.get("p_cal", -1) >= settings["confidence"] and "error" not in row["findings"])
        _flag(row, "lossy" if strong else "uncertain")


def _parse_ar(text, count):
    if "Could not find disc in AccurateRip database" in text:
        return "No entry", [("No entry", None)] * count
    matches = []
    for line in re.findall(r"^\s*AccurateRip: (.+)$", text, re.M):
        confidence = re.search(r"confidence (\d+)", line)
        if confidence:
            matches.append(("Verified", int(confidence[1])))
        elif "no match!" in line:
            matches.append(("Mismatch", None))
        elif "no checksums" in line:
            matches.append(("No checksum", None))
    if len(matches) != count:
        return "Lookup error", [("Lookup error", None)] * count
    verified = sum(match == "Verified" for match, _ in matches)
    failed = sum(match == "Mismatch" for match, _ in matches)
    if failed and verified:
        status = "Partial mismatch"
    elif failed == count:
        status = "Complete mismatch"
    else:
        status = "Verified" if verified == count else "Missing checksums"
    return status, matches


def _ar_lookup(rows):
    # Only reuse verified audio revisions, never a filename-only or unset MD5 key.
    root = os.environ.get("DATA_ROOT")
    revisions = [(r["evidence"].get("audio_md5"), r["duration"]) for r in rows]
    cache = None
    if root and all(md5 for md5, _ in revisions):
        key = hashlib.sha256(json.dumps(revisions).encode()).hexdigest()
        cache = Path(root) / "ar-cache" / (key + ".json")
        try:
            if time.time() - cache.stat().st_mtime < 86400 * 7:
                status, matches = json.loads(cache.read_text())
                if len(matches) == len(rows):
                    return status, matches, True
        except (OSError, ValueError, TypeError):
            pass
    for attempt in range(2):
        if attempt:
            time.sleep(2)
        try:
            proc = _run(["arver", "-t", *(r["path"] for r in rows)], 240)
            status, matches = _parse_ar(proc.stdout + proc.stderr, len(rows))
        except (OSError, subprocess.TimeoutExpired):
            status, matches = _parse_ar("", len(rows))
        if status != "Lookup error":
            break
    if cache and status != "Lookup error":
        try:
            cache.parent.mkdir(exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", dir=cache.parent, delete=False) as out:
                json.dump([status, matches], out)
            os.replace(out.name, cache)
        except OSError:
            pass  # An unwritable cache must not invalidate an actual lookup.
    return status, matches, False


def _verify_disc(rows):
    rows.sort(key=lambda r: r["track"])
    nums = [r["track"] for r in rows]
    totals = {r["evidence"].get("total") for r in rows} - {0, None}
    reason = ""
    if any(r["format"] != "flac" for r in rows):
        reason = "Non-FLAC or mixed disc"
    elif any(r["integrity"] not in PASSING for r in rows):
        reason = "Integrity or access error"
    elif nums != list(range(1, len(rows) + 1)) or totals - {len(rows)} or len(rows) > 99:
        reason = "Incomplete or ambiguous track order"
        if any(nums) or totals:
            for row in rows:
                _flag(row, "diagnostic")
    elif any((r["rate"], r["bits"], r["evidence"]["channels"]) != (44100, 16, 2) for r in rows):
        reason = "Not CD resolution"
    elif any(m and not re.search(r"\bcd\b|compact disc|hdcd", m, re.I)
             for m in (r["evidence"]["media"].strip() for r in rows)):
        reason = "Non-CD media tag"
    elif os.getenv("ACCURATERIP_ENABLED", "true").lower() in {"false", "0", "no"}:
        reason = "Disabled"
    if reason:
        for row in rows:
            row["evidence"]["eligibility"] = reason
        return
    status, matches, cached = _ar_lookup(rows)
    for row, (match, confidence) in zip(rows, matches, strict=True):
        row["accuraterip"] = match
        row["evidence"].update(disc_result=status, confidence=confidence, cached=cached)
        if match == "Mismatch":
            _flag(row, "partial_ar" if status == "Partial mismatch" else "uncertain")
        elif match == "Lookup error":
            _flag(row, "error")


def analyze_album(paths: list[str], workers: int, ml: bool, settings=None) -> list[dict]:
    """One JSON-compatible report per input path, preserving input order."""
    if not paths:
        return []
    workers = max(1, min(workers, len(paths)))
    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(_inspect, map(os.path.abspath, paths)))
    good = [r for r in rows if r["format"] == "flac" and r["integrity"] in PASSING]
    _spectrum(good, 30, workers)
    suspects = [r for r in good if r["verdict"] in SUSPECT and r["integrity"] in PASSING]
    _spectrum(suspects, 120, workers)
    _classify(suspects, ml, settings)
    discs = defaultdict(list)
    for row in rows:
        row["evidence"].setdefault("cnn", {"status": "Not selected" if ml else "Disabled"})
        discs[row["disc"]].append(row)
    for tracks in discs.values():
        _verify_disc(tracks)
    if all(r["integrity"] in PASSING for r in rows):
        from .levels import measure
        with ThreadPoolExecutor(workers) as pool:
            futures = [pool.submit(measure, path) for path in paths]
            for row, future in zip(rows, futures, strict=True):
                try:
                    row["levels"] = future.result()
                except (ValueError, OSError, subprocess.TimeoutExpired):
                    # Let the worker check for an active transfer before recording a failure.
                    _flag(row, "error")
                    row["evidence"]["levels_error"] = "Could not measure the full audio stream"
        if any("levels" not in row for row in rows):
            for row in rows:
                row.pop("levels", None)
    for row in rows:
        folder = Path(row["path"]).parent
        row["artist"] = row["artist"] or folder.parent.name
        row["album"] = row["album"] or folder.name
        # Tool diagnostics can include absolute input paths, even on a warning.
        for key, value in row["evidence"].items():
            if isinstance(value, str):
                row["evidence"][key] = value.replace(str(folder) + os.sep, "")
    return rows


if __name__ == "__main__" and sys.argv[1:2] == ["--cnn"]:
    _cnn_batch(sys.argv[2:])
