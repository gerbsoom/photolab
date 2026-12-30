"""Derive time-based photo series from the existing read-only index."""

import re
from datetime import datetime, timedelta, timezone


DEFAULT_RULES = {
    'max_time_gap_seconds': 300,
    'max_series_duration_seconds': 1800,
    'min_series_size': 3,
}
RULE_LIMITS = {
    'max_time_gap_seconds': (60, 7200),
    'max_series_duration_seconds': (60, 86400),
    'min_series_size': (2, 100),
}
FILENAME_TIME = re.compile(r'(PXL|IMG)_(\d{8})_(\d{6})')


def series_rules(query):
    rules = {key: int(query.get(key, [default])[0]) for key, default in DEFAULT_RULES.items()}
    for key, (minimum, maximum) in RULE_LIMITS.items():
        if not minimum <= rules[key] <= maximum:
            raise ValueError(f'{key}: erlaubt sind {minimum} bis {maximum}')
    return rules


def capture_time(value, path):
    """Return a timestamp in UTC or on the camera clock, with the zone kind."""
    if value:
        raw = str(value).strip()
        if len(raw) >= 19 and raw[10] in 'T ':
            try:
                stamp = datetime.fromisoformat(raw[:10].replace(':', '-') + raw[10:])
                if stamp.tzinfo is not None:
                    return stamp.astimezone(timezone.utc).replace(tzinfo=None), 'utc'
                return stamp, 'local'
            except (ValueError, OverflowError):
                pass
    match = FILENAME_TIME.match(path.rsplit('/', 1)[-1])
    if match:
        try:
            stamp = datetime.strptime(match[2] + match[3], '%Y%m%d%H%M%S')
            return stamp, 'utc' if match[1] == 'PXL' else 'local'
        except ValueError:
            pass
    return None, None


def series_groups(db, rules):
    rows = db.execute("""
        SELECT a.id, a.capture_date, min(f.relative_path) AS relative_path
        FROM assets a JOIN files f ON f.content_id = a.content_id
        WHERE f.kind = 'image' AND f.state = 'present'
        GROUP BY a.id
    """)
    time_sources = {'utc': [], 'local': []}
    for row in rows:
        stamp, zone = capture_time(row['capture_date'], row['relative_path'])
        if stamp is not None:
            time_sources[zone].append((stamp, row['id']))

    max_gap = timedelta(seconds=rules['max_time_gap_seconds'])
    max_duration = timedelta(seconds=rules['max_series_duration_seconds'])
    minimum = rules['min_series_size']
    groups = []
    # UTC and timestamps of unknown offset cannot share a timeline.
    for timeline in time_sources.values():
        timeline.sort()
        start = 0
        for index in range(1, len(timeline) + 1):
            if index < len(timeline):
                stamp = timeline[index][0]
                if stamp - timeline[index - 1][0] <= max_gap and stamp - timeline[start][0] <= max_duration:
                    continue
            if index - start >= minimum:
                groups.append([asset_id for _, asset_id in timeline[start:index]])
            start = index
    return groups
