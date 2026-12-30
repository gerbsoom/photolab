import json
import sqlite3
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import closing

import test_gallery
from photolab.features import SCHEMA, VERSION, feature_path
from photolab.findspots import assign_findspot, findspot_path, save_findspot, spatial_groups
from photolab.gallery import Handler, ThreadingHTTPServer, gallery_findspots, photo_locations


class FindspotTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_gallery.GalleryTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.db = self.fixture.db
        self.path = self.fixture.dbpath
        self.analysis = feature_path(self.path)

    def populate_gps(self):
        hashes = [row[0] for row in self.db.execute('SELECT c.sha256 FROM assets a JOIN contents c ON c.id=a.content_id ORDER BY a.id')]
        with closing(sqlite3.connect(self.analysis)) as writer, writer:
            writer.executescript(SCHEMA)
            writer.executemany('INSERT INTO features(sha256,version,lat,lon,captured) VALUES(?,?,?,?,?)', (
                (hashes[0], VERSION, 50.0, 7.0, '2022-03-18T10:00:00'),
                (hashes[1], VERSION, 50.00009, 7.0, '2024-03-18T10:00:00'),
            ))

    def test_radius_limits_and_date_line(self):
        def point(i, lat, lon, day):
            return {'id': i, 'sha256': str(i), 'lat': lat, 'lon': lon, 'visit_day': day}

        near = [point(i, lat, 0, f'2022-03-0{i}') for i, lat in enumerate((0, .00016, .00032), 1)]
        groups = spatial_groups(near, {}, {}, 20)
        self.assertEqual(list(groups), ['gps-1'])
        self.assertEqual([photo['id'] for photo in groups['gps-1'].gps], [1, 2])
        near[1]['visit_day'] = near[0]['visit_day']
        self.assertEqual(spatial_groups(near, {}, {}, 20), {})

        edge = [point(1, 0, 179.99995, '2022-03-01'), point(2, 0, -179.99995, '2026-03-01')]
        self.assertEqual(spatial_groups(edge, {}, {}, 20)['gps-1'].summary()['visit_days'], 2)

    def test_saved_findspot_and_manual_photo_survive_analysis_reset(self):
        empty = gallery_findspots(self.db, self.path, {})
        self.assertEqual(empty, {'items': [], 'has_gps': False})
        self.populate_gps()
        before = gallery_findspots(self.db, self.path, {'asset': ['1']})
        suggestion = before['items'][0]
        self.assertEqual((suggestion['key'], suggestion['visit_days'], before['gps']), ('gps-1', 2, 'gps-1'))
        self.assertFalse(findspot_path(self.path).exists())
        self.assertFalse(gallery_findspots(self.db, self.path, {'radius': ['5']})['items'])

        key = save_findspot(self.db, self.path, 'gps-1', 'Alter Steinbruch', 20)
        with self.assertRaises(FileNotFoundError):
            save_findspot(self.db, self.path, 'gps-1', 'Doppelt', 20)
        assign_findspot(self.db, self.path, 3, key)
        assign_findspot(self.db, self.path, 1, key)
        found = gallery_findspots(self.db, self.path, {'asset': ['3']})
        self.assertEqual((found['manual'], found['gps']), (key, None))
        saved = gallery_findspots(self.db, self.path, {}, key)
        self.assertEqual(saved['spot']['total'], 3)
        self.assertEqual({photo['id']: photo['membership'] for photo in saved['items']}, {1:'both', 2:'gps', 3:'manual'})

        self.analysis.unlink()
        saved = gallery_findspots(self.db, self.path, {}, key)
        self.assertEqual(saved['spot']['name'], 'Alter Steinbruch')
        self.assertEqual({photo['id'] for photo in saved['items']}, {1, 3})
        assign_findspot(self.db, self.path, 3, None)
        self.assertIsNone(gallery_findspots(self.db, self.path, {'asset': ['3']})['manual'])

    def test_map_keeps_capture_and_confirmed_findspot_separate(self):
        self.populate_gps()
        key = save_findspot(self.db, self.path, 'gps-1', 'Hang', 20)
        location = {'name':'Hang', 'lat':50.0, 'lon':7.0, 'radius':20}
        self.assertEqual(photo_locations(self.db, self.path, 2), {
            'capture': {'lat':50.00009, 'lon':7.0}, 'findspot': None,
        })
        self.assertEqual(photo_locations(self.db, self.path, 3), {'capture':None, 'findspot':None})
        assign_findspot(self.db, self.path, 3, key)
        self.assertEqual(photo_locations(self.db, self.path, 3), {'capture':None, 'findspot':location})
        assign_findspot(self.db, self.path, 2, key)
        self.assertEqual(photo_locations(self.db, self.path, 2), {
            'capture': {'lat':50.00009, 'lon':7.0}, 'findspot':location,
        })

    def test_http_writes_require_gallery_origin(self):
        self.populate_gps()
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            server.allowed_hosts = {'127.0.0.1'}
            server.db_path = self.path
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            origin = f'http://127.0.0.1:{server.server_port}'
            endpoint = origin + '/api/findspots'
            payload = json.dumps({'candidate':'gps-1', 'name':'Hang', 'radius':20}).encode()
            try:
                headers = {'Content-Type':'application/json', 'Origin':'http://example.test'}
                with self.assertRaises(urllib.error.HTTPError) as rejected:
                    urllib.request.urlopen(urllib.request.Request(endpoint, data=payload, headers=headers), timeout=5)
                with rejected.exception as error:
                    self.assertEqual(error.code, 403)
                self.assertFalse(findspot_path(self.path).exists())

                headers['Origin'] = origin
                request = urllib.request.Request(endpoint, data=payload, headers=headers)
                with urllib.request.urlopen(request, timeout=5) as response:
                    self.assertEqual(response.status, 201)
                    key = json.load(response)['key']
                with urllib.request.urlopen(endpoint + '/' + key, timeout=5) as response:
                    self.assertEqual(json.load(response)['spot']['name'], 'Hang')
            finally:
                server.shutdown()
                worker.join()
