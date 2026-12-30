import sqlite3
import unittest
from contextlib import closing

import test_gallery
from photolab.calibration import calibrate
from photolab.features import SCHEMA, VERSION, feature_path
from photolab.gallery import build_group_snapshot, gallery_chronology, gallery_map, gallery_tours
from photolab.groups import group_path, latest_run
from photolab.tours import assign_tour, build_tours, save_tour, tour_rules


class TourTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_gallery.GalleryTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.db = self.fixture.db
        self.path = self.fixture.dbpath
        self.populate()

    def populate(self):
        dates = ('2022-03-18T23:40:00+01:00', '2022-03-19T00:05:00+01:00', '2022-03-19T00:15:00+01:00')
        with closing(sqlite3.connect(self.path)) as writer, writer:
            writer.executemany('UPDATE assets SET capture_date=? WHERE id=?', zip(dates, (1, 2, 3)))
        self.hashes = [row[0] for row in self.db.execute('SELECT c.sha256 FROM assets a JOIN contents c ON c.id=a.content_id ORDER BY a.id')]
        with closing(sqlite3.connect(feature_path(self.path))) as writer, writer:
            writer.executescript(SCHEMA)
            features = (('0000000000000000', 50.0), ('0000000000000001', 50.00009), ('ffffffffffffffff', None))
            writer.executemany('INSERT INTO features(sha256,version,phash,dhash,lat,lon,captured) VALUES(?,?,?,?,?,?,?)', (
                (sha, VERSION, phash, phash, lat, 7.0 if lat else None, stamp[:19])
                for sha, stamp, (phash, lat) in zip(self.hashes, dates, features)
            ))

    def test_calendar_boundary_and_manual_merge_preserved_across_runs(self):
        catalog = gallery_tours(self.db, self.path, {'fragments':['1']})
        self.assertEqual([(t['first_day'], t['total']) for t in catalog['items']], [('2022-03-19', 2), ('2022-03-18', 1)])
        self.assertEqual(gallery_tours(self.db, self.path, {})['items'], [])
        self.assertFalse(group_path(self.path).exists())
        key = save_tour(self.db, self.path, [t['key'] for t in catalog['items']], 'Nachttour', tour_rules({}))
        saved = gallery_tours(self.db, self.path, {}, key)
        self.assertEqual([photo['id'] for photo in saved['items']], [1, 2, 3])
        self.assertEqual((saved['tour']['first_day'], saved['tour']['last_day']), ('2022-03-18', '2022-03-19'))

        config = {'min_series_size':['2'], 'max_time_gap_seconds':['1800'], 'max_series_duration_seconds':['7200']}
        run = build_group_snapshot(self.db, self.path, config)
        stored = latest_run(self.path)
        self.assertEqual(stored['id'], run['id'])
        self.assertEqual(stored['parameters']['series']['min_series_size'], 2)
        with closing(sqlite3.connect(group_path(self.path))) as reader:
            self.assertEqual(reader.execute('SELECT count(*) FROM analyzed_members').fetchone()[0], 3)
        self.assertEqual(gallery_tours(self.db, self.path, {}, key)['total'], 3)
        assign_tour(self.db, self.path, self.hashes[2], None)
        self.assertEqual(gallery_tours(self.db, self.path, {}, key)['total'], 2)

    def test_proposal_limits(self):
        values = [('10:00', 50), ('10:10', 50.0001), ('10:20', 50.0002), ('10:32', 51),
                  ('10:44', 51.0001), ('10:56', 51.0002), ('11:10', 51.0003), ('12:00', 51.0003)]
        photos = [{'id': i, 'sha256': f'h{i}', 'capture_date': f'2022-03-18T{clock}:00',
                   'relative_path': f'{i}.jpg', 'lat': lat, 'lon': 7} for i, (clock, lat) in enumerate(values)]
        limits = tour_rules({'tour_duration_min':['30']})
        catalog = build_tours(photos, {}, {}, limits)
        self.assertEqual([len(tour.photos) for tour in catalog.values()], [3, 3, 1, 1])
        self.assertEqual([tour.kind for tour in catalog.values()], ['proposal', 'proposal', 'fragment', 'fragment'])

    def test_filtered_chronology_and_map_layers(self):
        q = {'period':['day'], 'tag':['mineral'], 'limit':['1']}
        page = gallery_chronology(self.db, self.path, q)
        self.assertEqual((page['total'], page['card_total']), (2, 2))
        self.assertEqual(page['items'][0]['chrono_key'], '2022-03-19')
        older_first = gallery_chronology(self.db, self.path, {**q, 'order':['date_asc']})
        self.assertEqual(older_first['items'][0]['chrono_key'], '2022-03-18')
        page = gallery_chronology(self.db, self.path, {**q, 'cursor':[str(page['next_cursor'])]})
        self.assertEqual(page['items'][0]['chrono_key'], '2022-03-18')
        self.assertEqual(gallery_chronology(self.db, self.path, q, '2022-03-19')['items'][0]['id'], 2)

        keys = [t['key'] for t in gallery_tours(self.db, self.path, {'fragments':['1']})['items']]
        key = save_tour(self.db, self.path, keys, 'Begehung', tour_rules({}))
        chronology = gallery_chronology(self.db, self.path, {'period':['tour'], 'tag':['mineral']})
        self.assertEqual((chronology['items'][0]['chrono_key'], chronology['items'][0]['chrono_count']), (key, 2))
        maps = gallery_map(self.db, self.path, {})
        self.assertEqual((len(maps['photos']), len(maps['findspots']), len(maps['tours'])), (2, 1, 1))
        self.assertEqual(maps['tours'][0]['track'], [[50.0,7.0], [50.00009,7.0]])

    def test_calibration_distances_report_missing_pairs_and_sweep(self):
        path = self.fixture.base / 'pairs.csv'
        path.write_text('asset_a,asset_b,same,label\n1,2,1,nass-trocken\n1,3,0,anderer Fund\n1,8,1,fehlt\n', encoding='utf-8')
        result = calibrate(self.path, path, sweep=True)
        self.assertEqual([p['phash_distance'] for p in result['pairs']], [1,64])
        self.assertEqual((result['summary']['tp'], result['summary']['tn']), (1,1))
        self.assertEqual(len(result['skipped']), 1)
        self.assertEqual((result['thresholds'][0]['fn'], result['thresholds'][64]['fp']), (1,1))
