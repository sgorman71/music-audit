"""Library-wide analysis settings, review rules and saved filters."""
import json

LEVEL_FLAGS = {'attenuation', 'quiet', 'vinyl', 'vinyl_possible', 'quiet_dynamic',
               'quiet_verified', 'imbalance'}
LEVEL_ACCEPT = ['vinyl_possible', 'quiet_dynamic', 'quiet_verified']
LEVEL_LIMITS = {
    'quiet_lufs': (-19, -70, 0), 'low_peak': (-6, -60, 0),
    'level_tracks': (3, 1, 10000), 'level_percent': (60, 1, 100),
    'imbalance_db': (4, 0.1, 60), 'dynamic_plr': (15, 1, 60),
    'vinyl_possible': (50, 1, 100), 'vinyl_probable': (80, 1, 100),
}

DEFAULTS = dict(confidence=0.90, windows=3, spread=0.25, min_tracks=1, min_percent=0,
                accept=['diagnostic', 'uncertain', *LEVEL_ACCEPT],
                **{key: limits[0] for key, limits in LEVEL_LIMITS.items()})
ACCEPTABLE = {'partial_ar', 'lossy', 'padded', 'upsampled', 'diagnostic', 'uncertain'} | LEVEL_FLAGS


def policy(db):
    row = db.execute("SELECT value FROM settings WHERE key='policy'").fetchone()
    if not row:
        return DEFAULTS
    saved = json.loads(row[0])
    if 'quiet_lufs' not in saved:  # 0.2.x had no level findings or thresholds.
        saved['accept'] += LEVEL_ACCEPT
    return DEFAULTS | saved


def validate(settings):
    if not isinstance(settings, dict) or settings.keys() != DEFAULTS.keys():
        raise ValueError('Incomplete settings')
    for name, low, high in [('confidence', 0, 1), ('windows', 1, 100), ('spread', 0, 1),
                            ('min_tracks', 1, 10000), ('min_percent', 0, 100),
                            *((k, lo, hi) for k, (_, lo, hi) in LEVEL_LIMITS.items())]:
        value = settings[name]
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError('Out of range: ' + name)
        if name in ('windows', 'min_tracks', 'level_tracks') and type(value) is not int:
            raise ValueError('Expected whole number: ' + name)
    if not settings['spread']:
        raise ValueError('Spread must be positive')
    if settings['vinyl_probable'] < settings['vinyl_possible']:
        raise ValueError('Probable vinyl score must be at least the possible score')
    flags = settings['accept']
    if (not isinstance(flags, list) or not all(isinstance(f, str) and f in ACCEPTABLE for f in flags)
            or len(set(flags)) != len(flags)):
        raise ValueError('Invalid acceptance rules')


def decision(flags, settings):
    if not flags:
        return 'Resolved'
    return 'Accepted' if set(flags) <= set(settings['accept']) else 'Open'


def views(db):
    return [dict(name=name, query=json.loads(query), default=bool(home))
            for name, query, home in db.execute('SELECT * FROM views ORDER BY name COLLATE NOCASE')]


def view_name(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 80:
        raise ValueError('Provide a view name of up to 80 characters')
    return value.strip()


def edit_view(db, body):
    name = view_name(body.get('name'))
    found = db.execute('SELECT 1 FROM views WHERE name=?', (name,)).fetchone()
    if not found and 'query' not in body:
        raise ValueError('View no longer exists')
    if body.get('delete') is True:
        db.execute('DELETE FROM views WHERE name=?', (name,))
        return
    if 'rename' in body:
        target = view_name(body['rename'])
        if name != target and db.execute('SELECT 1 FROM views WHERE name=?', (target,)).fetchone():
            raise ValueError('A view with that name already exists')
        db.execute('UPDATE views SET name=? WHERE name=?', (target, name))
        return
    if 'query' in body:
        if found and body.get('replace') is not True:
            raise ValueError('A view with that name already exists')
        query = body['query']
        allowed = {'queue', 'q', 'status', 'sort', 'mode', 'format', 'codes', 'artist', 'min_lufs', 'max_lufs'}
        if (not isinstance(query, dict) or not set(query) <= allowed or len(json.dumps(query)) > 4096
                or any(not isinstance(v, str) for k, v in query.items() if k != 'codes')):
            raise ValueError('Invalid saved filter')
        if query.get('queue', 'All') not in {'All', 'Open', 'Reviewed', 'Scan errors'}:
            raise ValueError('Unknown queue')
        codes = query.get('codes', [])
        if not isinstance(codes, list) or not all(isinstance(c, str) for c in codes):
            raise ValueError('Invalid finding filters')
        db.execute('''INSERT INTO views(name,query) VALUES(?,?)
                      ON CONFLICT(name) DO UPDATE SET query=excluded.query''', (name, json.dumps(query)))
    if 'default' in body:
        if type(body['default']) is not bool:
            raise ValueError('Invalid home selection')
        if body['default']:
            db.execute('UPDATE views SET home=0 WHERE home=1')
        db.execute('UPDATE views SET home=? WHERE name=?', (body['default'], name))
