"""GPS-based suggestions and separately stored, user-confirmed findspots."""

import math
import sqlite3
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from itertools import product
from pathlib import Path

from .features import VERSION, distance, feature_path
from .series import capture_time


DEFAULT_RADIUS = 20
MAX_RADIUS = 200
NEARBY_CELLS = tuple(product((-1, 0, 1), repeat=3))
SCHEMA = """
BEGIN;
CREATE TABLE IF NOT EXISTS findspots (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL,
    radius INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS assignments (
    sha256 TEXT PRIMARY KEY, findspot_id INTEGER NOT NULL REFERENCES findspots(id)
);
COMMIT;
"""


@dataclass
class Findspot:
    key: str
    lat: float
    lon: float
    radius: int
    name: str | None = None
    gps: list = field(default_factory=list)
    manual: list = field(default_factory=list)

    @property
    def days(self):
        return {photo['visit_day'] for photo in self.gps if photo['visit_day']}

    def summary(self):
        unique = {photo['id'] for photo in self.gps + self.manual}
        days = sorted(self.days)
        photos = self.gps or self.manual
        return {'key': self.key, 'name': self.name, 'radius': self.radius,
                'visit_days': len(days), 'first_day': days[0] if days else None,
                'last_day': days[-1] if days else None, 'preview_id': photos[0]['id'] if photos else None,
                'gps_count': len(self.gps),
                'manual_count': len(self.manual), 'total': len(unique)}


def findspot_radius(value):
    radius = int(value)
    if not 5 <= radius <= MAX_RADIUS:
        raise ValueError(f'Fundstellenradius muss zwischen 5 und {MAX_RADIUS} Metern liegen.')
    return radius


def findspot_path(index_path):
    path = Path(index_path).resolve()
    return path.with_suffix(path.suffix + '.findspots.sqlite')


def indexed_positions(index_path, sha=None):
    analysis = feature_path(index_path)
    if not analysis.is_file():
        return {}
    with closing(sqlite3.connect(analysis.as_uri() + '?mode=ro', uri=True)) as reader:
        if not reader.execute("SELECT 1 FROM sqlite_schema WHERE name='features'").fetchone():
            return {}
        query = """SELECT sha256, lat, lon, substr(captured,1,10) FROM features
                   WHERE version=? AND lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180"""
        params = (VERSION,)
        if sha is not None:
            query += ' AND sha256=?'
            params += (sha,)
        return {key: (lat, lon, day) for key, lat, lon, day in reader.execute(query, params)}


def photo_index(db, index_path):
    photos = [dict(row) for row in db.execute("""
        WITH active AS (SELECT content_id, min(id) AS file_id FROM files
                        WHERE kind='image' AND state='present' GROUP BY content_id)
        SELECT a.id, c.sha256, a.capture_date, f.relative_path, f.extension
        FROM active x JOIN assets a ON a.content_id=x.content_id
        JOIN contents c ON c.id=x.content_id JOIN files f ON f.id=x.file_id ORDER BY a.id
    """)]
    positions = indexed_positions(index_path)
    for photo in photos:
        photo['lat'], photo['lon'], photo['visit_day'] = positions.get(photo['sha256'], (None, None, None))
    return photos


def assigned_findspot(index_path, sha):
    path = findspot_path(index_path)
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as reader:
        if not reader.execute("SELECT 1 FROM sqlite_schema WHERE name='assignments'").fetchone():
            return None
        reader.row_factory = sqlite3.Row
        row = reader.execute("""SELECT s.name, s.lat, s.lon, s.radius FROM assignments a
                                JOIN findspots s ON s.id=a.findspot_id WHERE a.sha256=?""", (sha,)).fetchone()
        return dict(row) if row is not None else None


def stored_findspots(reader):
    if not reader.execute("SELECT 1 FROM sqlite_schema WHERE name='assignments'").fetchone():
        return {}, {}
    spots = {f'saved-{spot_id}': Findspot(f'saved-{spot_id}', lat, lon, radius, name)
             for spot_id, name, lat, lon, radius in reader.execute('SELECT id,name,lat,lon,radius FROM findspots ORDER BY id')}
    links = {sha: f'saved-{spot_id}' for sha, spot_id in reader.execute('SELECT sha256,findspot_id FROM assignments')}
    return spots, links


def coordinate_cell(lat, lon, width):
    # Cartesian cells on the sphere also work near poles and the date line.
    lat, lon = map(math.radians, (lat, lon))
    scale = 6371000 / width
    return tuple(math.floor(component * scale) for component in (
        math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)))


def spatial_groups(photos, saved, links, radius):
    cells = defaultdict(list)
    width = max(radius, max((spot.radius for spot in saved.values()), default=radius))
    for spot in saved.values():
        cells[coordinate_cell(spot.lat, spot.lon, width)].append(spot)
    suggestions = {}
    for photo in photos:
        lat, lon = photo['lat'], photo['lon']
        if linked := saved.get(links.get(photo['sha256'])):
            linked.manual.append(photo)
        if lat is None:
            continue

        x, y, z = coordinate_cell(lat, lon, width)
        nearest = None
        nearest_rank = (math.inf, True)
        for dx, dy, dz in NEARBY_CELLS:
            for spot in cells.get((x + dx, y + dy, z + dz), ()):
                meters = distance(lat, lon, spot.lat, spot.lon)
                rank = (meters, spot.name is None)
                if meters <= spot.radius and rank < nearest_rank:
                    nearest, nearest_rank = spot, rank
        if nearest is None:
            key = f'gps-{photo["id"]}'
            nearest = suggestions[key] = Findspot(key, lat, lon, radius)
            cells[x, y, z].append(nearest)
        # A manual link can coexist with GPS evidence without duplicating the tile.
        nearest.gps.append(photo)
    return {**saved, **{key: spot for key, spot in suggestions.items() if len(spot.days) >= 2}}


def findspot_catalog(db, index_path, radius, photos=None):
    if photos is None:
        photos = photo_index(db, index_path)
    path = findspot_path(index_path)
    saved, links = {}, {}
    if path.is_file():
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as reader, reader:
            reader.execute('BEGIN')
            saved, links = stored_findspots(reader)
    return spatial_groups(photos, saved, links, radius), links, any(photo['lat'] is not None for photo in photos)


def findspot_photos(spot):
    photos = {photo['id']: (photo, 'gps') for photo in spot.gps}
    for photo in spot.manual:
        photos[photo['id']] = (photo, 'both' if photo['id'] in photos else 'manual')
    def order(item):
        photo = item[0]
        stamp, _ = capture_time(photo['capture_date'], photo['relative_path'])
        return stamp or datetime.min, photo['id']

    ordered = sorted(photos.values(), key=order, reverse=True)
    return [{**{key: photo[key] for key in ('id', 'capture_date', 'relative_path', 'extension')}, 'membership': source}
            for photo, source in ordered]


def active_sha(db, asset_id):
    row = db.execute("""
        SELECT c.sha256 FROM assets a JOIN contents c ON c.id=a.content_id
        WHERE a.id=? AND EXISTS (SELECT 1 FROM files f WHERE f.content_id=c.id AND f.kind='image' AND f.state='present')
    """, (asset_id,)).fetchone()
    if row is None:
        raise FileNotFoundError('Bild nicht im aktuellen Index gefunden.')
    return row[0]


def archive_writer(db, index_path, path, schema):
    for row in db.execute('SELECT base_path FROM storage_roots'):
        if path.resolve().is_relative_to(Path(row[0]).resolve()):
            raise ValueError('Die Benutzerdatenbank darf nicht im Fotoarchiv liegen.')
    protected = (Path(index_path), feature_path(index_path))
    if path.is_symlink() or any(path.exists() and other.exists() and path.samefile(other)
                                for other in protected):
        raise ValueError('Benutzerdaten brauchen eine eigene Datenbank.')
    writer = sqlite3.connect(path, timeout=10)
    try:
        writer.execute('PRAGMA foreign_keys=ON')
        writer.executescript(schema)
    except sqlite3.Error:
        writer.close()
        raise
    return writer


def findspot_writer(db, index_path):
    return archive_writer(db, index_path, findspot_path(index_path), SCHEMA)


def save_findspot(db, index_path, candidate, name, radius):
    name = name.strip()
    if not 1 <= len(name) <= 80:
        raise ValueError('Bitte einen Fundstellennamen mit 1 bis 80 Zeichen eingeben.')
    if not candidate.startswith('gps-'):
        raise ValueError('Ungültiger Fundstellenvorschlag.')
    photos = photo_index(db, index_path)
    with closing(findspot_writer(db, index_path)) as writer, writer:
        writer.execute('BEGIN IMMEDIATE')
        saved, links = stored_findspots(writer)
        spot = spatial_groups(photos, saved, links, radius).get(candidate)
        if spot is None or spot.name is not None:
            raise FileNotFoundError('Fundstellenvorschlag nicht mehr verfügbar. Bitte Liste aktualisieren.')
        row = writer.execute('INSERT INTO findspots(name,lat,lon,radius) VALUES(?,?,?,?)',
                             (name, spot.lat, spot.lon, spot.radius))
        return f'saved-{row.lastrowid}'


def assign_findspot(db, index_path, asset_id, spot_key):
    sha = active_sha(db, asset_id)
    if spot_key is not None and (not isinstance(spot_key, str) or not spot_key.startswith('saved-')):
        raise ValueError('Bitte eine gespeicherte Fundstelle auswählen.')
    if spot_key is None and not findspot_path(index_path).is_file():
        return
    with closing(findspot_writer(db, index_path)) as writer, writer:
        writer.execute('BEGIN IMMEDIATE')
        if spot_key is None:
            writer.execute('DELETE FROM assignments WHERE sha256=?', (sha,))
        else:
            spot_id = int(spot_key.removeprefix('saved-'))
            if not writer.execute('SELECT 1 FROM findspots WHERE id=?', (spot_id,)).fetchone():
                raise FileNotFoundError('Gespeicherte Fundstelle nicht gefunden.')
            writer.execute('''INSERT INTO assignments(sha256,findspot_id) VALUES(?,?)
                              ON CONFLICT(sha256) DO UPDATE SET findspot_id=excluded.findspot_id''', (sha, spot_id))
