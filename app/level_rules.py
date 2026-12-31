"""Classify cached loudness and vinyl evidence without reading audio again."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from statistics import median

from .policy import LEVEL_FLAGS


def classify(tracks, album, settings):
    """Replace just level findings. Only supporting tracks receive album flags."""
    for t in tracks:
        t['findings'] = [f for f in t['findings'] if f not in LEVEL_FLAGS]
    eligible = [t for t in tracks if t['levels']['seconds'] >= 60 and t['levels']['lufs'] is not None]
    verified = all(t.get('accuraterip') == 'Verified' for t in tracks)

    def enough(rows):
        return (len(rows) >= settings['level_tracks'] and
                len(rows) * 100 >= len(eligible) * settings['level_percent'])

    def flag(rows, code):
        for row in rows:
            row['findings'].append(code)

    quiet = [t for t in eligible if t['levels']['lufs'] < settings['quiet_lufs']]
    if enough(quiet) and album['lufs'] is not None and album['lufs'] < settings['quiet_lufs']:
        # A quiet but dynamic recording can still peak near full scale.
        code = 'quiet'
        if verified:
            code = 'quiet_verified'
        elif album['plr'] is not None and album['med_peak'] is not None:
            low = album['med_peak'] < settings['low_peak']
            dynamic = album['plr'] >= settings['dynamic_plr']
            if low and not dynamic:
                code = 'attenuation'
            elif dynamic and not low:
                code = 'quiet_dynamic'
        flag(quiet, code)

    # Opposite imbalances in separate songs are not a consistent channel problem.
    stereo = [t for t in eligible if t['levels']['lr'] is not None]
    imbalance = max(([t for t in stereo if sign * t['levels']['lr'] >= settings['imbalance_db']]
                     for sign in (-1, 1)), key=len)
    if enough(imbalance):
        flag(imbalance, 'imbalance')

    hits = [t for t in eligible
            if album['rpm'] and t['levels']['rpm'] and abs(album['rpm'] - t['levels']['rpm']) < 2
            and (t['levels']['vinyl'] or 0) >= settings['vinyl_possible']]
    score = album['vinyl'] or 0
    if hits and score >= settings['vinyl_possible']:
        probable = enough(hits) and score >= settings['vinyl_probable'] and not verified
        flag(hits, 'vinyl' if probable else 'vinyl_possible')
    album.update(eligible=len(eligible), quiet_tracks=len(quiet), vinyl_hits=len(hits),
                 imbalance_tracks=len(imbalance))


def add_context(rows):
    """Collection statistics use one observation per measured album, including ties."""
    by_artist = defaultdict(list)
    values = []
    for row in rows:
        value = row.get('levels', {}).get('lufs')
        if value is not None:
            values.append(value)
            by_artist[row['artist']].append(value)
    if not values:
        return
    values.sort()
    center = median(values)
    medians = {name: median(group) for name, group in by_artist.items()}
    for row in rows:
        value = row.get('levels', {}).get('lufs')
        if value is None:
            continue
        rank = (bisect_left(values, value) + bisect_right(values, value) - 1) / 2
        percentile = 100 * rank / (len(values) - 1) if len(values) > 1 else 50
        row['levels'].update(library_median=round(center, 2), percentile=round(percentile, 1),
                             artist_median=round(medians[row['artist']], 2))
