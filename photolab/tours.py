"""Time- and distance-based tour proposals; saved tours are user decisions."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from .features import distance
from .findspots import photo_index
from .groups import read_groups, saved_tours, write_groups
from .series import capture_time


DEFAULT_RULES = {'tour_gap_min': 45, 'tour_duration_min': 360, 'tour_radius_m': 5000}
RULE_LIMITS = {'tour_gap_min': (5, 180), 'tour_duration_min': (30, 720), 'tour_radius_m': (250, 30000)}
VERSION = 1


def tour_rules(query):
    rules = {key: int(query.get(key, [default])[0]) for key, default in DEFAULT_RULES.items()}
    for key, value in rules.items():
        minimum, maximum = RULE_LIMITS[key]
        if not minimum <= value <= maximum:
            raise ValueError(f'{key}: erlaubt sind {minimum} bis {maximum}')
    return rules


def photo_clock(photo):
    raw = photo['capture_date']
    stamp, zone = capture_time(raw, '')
    if stamp is not None:
        value = str(raw).strip()
        return stamp, zone, value[:10].replace(':', '-'), value[11:16]
    stamp, zone = capture_time(None, photo['relative_path'])
    if stamp is not None:
        return stamp, zone, stamp.date().isoformat(), stamp.strftime('%H:%M')
    if raw:
        try:
            day = datetime.fromisoformat(str(raw).strip()[:10].replace(':', '-')).date().isoformat()
            return None, None, day, None
        except ValueError:
            pass
    return None, None, None, None


@dataclass
class Tour:
    key: str
    photos: list
    name: str | None = None

    @property
    def kind(self):
        if self.name is not None:
            return 'saved'
        if len(self.photos) >= 3 and sum(photo['lat'] is not None for photo in self.photos) >= 2:
            return 'proposal'
        return 'fragment'

    def summary(self):
        days = sorted({photo['tour_day'] for photo in self.photos if photo['tour_day']})
        start = next((photo for photo in self.photos if photo['tour_time']), {})
        end = next((photo for photo in reversed(self.photos) if photo['tour_time']), {})
        return {'key': self.key, 'name': self.name, 'kind': self.kind, 'total': len(self.photos),
                'first_day': days[0] if days else None, 'last_day': days[-1] if days else None,
                'start': start.get('tour_time'), 'start_clock': start.get('tour_clock'),
                'end_clock': end.get('tour_clock'), 'preview_id': self.photos[0]['id'] if self.photos else None}


def build_tours(photos, names, members, rules):
    timelines = defaultdict(list)
    saved = {key: [] for key in names}
    for photo in photos:
        stamp, zone, day, clock = photo_clock(photo)
        photo = {**photo, 'tour_time': stamp.isoformat(timespec='seconds') if stamp else None,
                 'tour_day': day, 'tour_clock': clock}
        if key := members.get(photo['sha256']):
            saved[key].append(photo)
        else:
            # Unknown times remain available for manual assignment from the image detail.
            if stamp is not None:
                timelines[(day, zone)].append((stamp, photo['id'], photo))

    tours = {key: Tour(key, sorted(items, key=lambda p: (p['tour_day'] or '', p['tour_time'] or '', p['id'])), names[key])
             for key, items in saved.items()}
    for sequence in timelines.values():
        sequence.sort()
        segment = []
        anchor = None
        previous = start = sequence[0][0]
        for stamp, _, photo in sequence:
            position = (photo['lat'], photo['lon']) if photo['lat'] is not None else None
            too_far = position is not None and anchor is not None and distance(*anchor, *position) > rules['tour_radius_m']
            if segment and (too_far or (stamp - previous).total_seconds() > rules['tour_gap_min'] * 60
                            or (stamp - start).total_seconds() > rules['tour_duration_min'] * 60):
                key = 'auto-' + segment[0]['sha256']
                tours[key] = Tour(key, segment)
                segment, anchor, start = [], None, stamp
            segment.append(photo)
            if anchor is None:
                anchor = position
            previous = stamp
        key = 'auto-' + segment[0]['sha256']
        tours[key] = Tour(key, segment)
    return tours


def tour_catalog(db, index_path, rules, photos=None):
    if photos is None:
        photos = photo_index(db, index_path)
    with read_groups(index_path) as reader:
        names, members = saved_tours(reader)
    return build_tours(photos, names, members, rules)


def save_tour(db, index_path, keys, name, rules):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        raise ValueError('Bitte einen Tournamen mit 1 bis 80 Zeichen eingeben.')
    if not isinstance(keys, list) or not 1 <= len(keys) <= 200 or not all(isinstance(key, str) for key in keys):
        raise ValueError('Bitte bis zu 200 Tourabschnitte auswählen.')
    keys = list(dict.fromkeys(keys))
    photos = photo_index(db, index_path)
    with write_groups(db, index_path) as writer:
        names, members = saved_tours(writer)
        catalog = build_tours(photos, names, members, rules)
        if any(key not in catalog for key in keys):
            raise FileNotFoundError('Ein Tourabschnitt hat sich geändert. Bitte die Liste aktualisieren.')
        existing = [key for key in keys if key in names]
        if len(existing) > 1:
            raise ValueError('Bitte höchstens eine gespeicherte Tour auswählen, um sie zu erweitern.')
        if existing:
            tour_id = int(existing[0].removeprefix('saved-'))
            writer.execute('UPDATE tours SET name=? WHERE id=?', (name.strip(), tour_id))
        else:
            tour_id = writer.execute('INSERT INTO tours(name) VALUES(?)', (name.strip(),)).lastrowid
        writer.executemany('INSERT INTO tour_members VALUES(?,?)', (
            (photo['sha256'], tour_id) for key in keys if key not in names for photo in catalog[key].photos
        ))
        return f'saved-{tour_id}'


def assign_tour(db, index_path, sha, tour_key):
    if tour_key is not None and (not isinstance(tour_key, str) or not tour_key.startswith('saved-')):
        raise ValueError('Bitte eine gespeicherte Tour auswählen.')
    with write_groups(db, index_path) as writer:
        if tour_key is None:
            writer.execute('DELETE FROM tour_members WHERE sha256=?', (sha,))
            return
        tour_id = int(tour_key.removeprefix('saved-'))
        if not writer.execute('SELECT 1 FROM tours WHERE id=?', (tour_id,)).fetchone():
            raise FileNotFoundError('Gespeicherte Tour nicht gefunden.')
        writer.execute('INSERT INTO tour_members VALUES(?,?) ON CONFLICT(sha256) DO UPDATE SET tour_id=excluded.tour_id',
                       (sha, tour_id))
