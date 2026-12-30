import sqlite3
import unittest
from contextlib import closing
from datetime import datetime

import test_gallery
from photolab.gallery import gallery_series, grouped_gallery, tags
from photolab.series import capture_time, series_groups, series_rules


class SeriesTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_gallery.GalleryTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.db = self.fixture.db
        self.set_dates('2022:03:18 10:00:00', '2022-03-18 10:04:00', '2022-03-18T10:08:00')

    def set_dates(self, *dates):
        self.db.rollback()
        with closing(sqlite3.connect(self.fixture.dbpath)) as writer:
            writer.executemany('UPDATE assets SET capture_date=? WHERE id=?', zip(dates, (1, 2, 3)))
            writer.commit()
        self.db.execute('BEGIN')

    def test_gap_duration_and_minimum(self):
        self.assertEqual(series_groups(self.db, series_rules({})), [[1, 2, 3]])
        for key, value in (('max_time_gap_seconds', '180'), ('max_series_duration_seconds', '420'), ('min_series_size', '4')):
            with self.subTest(key=key):
                self.assertEqual(series_groups(self.db, series_rules({key: [value]})), [])
        with self.assertRaises(ValueError):
            series_rules({'min_series_size': ['0']})

    def test_membership_precedes_filters_and_members_can_be_paged(self):
        filters = {'tag': ['mineral'], 'folder': ['2022'], 'order': ['date_desc']}
        result = grouped_gallery(self.db, filters)
        self.assertEqual((result['total'], result['card_total']), (2, 1))
        cover = result['items'][0]
        self.assertEqual((cover['id'], cover['series_id'], cover['series_count'], cover['series_size']), (1, 1, 2, 3))
        self.assertEqual({tag['name']: tag['count'] for tag in tags(self.db, {**filters, 'scope': ['search']})}, {'mineral': 2, 'quartz': 1})

        first = gallery_series(self.db, {**filters, 'limit': ['1']}, cover['series_id'])
        second = gallery_series(self.db, {**filters, 'limit': ['1'], 'cursor': [str(first['next_cursor'])]}, cover['series_id'])
        self.assertEqual([photo['id'] for photo in first['items'] + second['items']], [1, 2])
        self.assertIsNone(second['next_cursor'])
        self.assertEqual([photo['id'] for photo in gallery_series(self.db, {}, 3)['items']], [1, 2, 3])

    def test_unknown_dates_remain_single_and_mixed_grid_pages(self):
        self.set_dates('2022:03:18 10:00:00', '2022-03-18 10:04:00', None)
        q = {'order': ['date_asc'], 'limit': ['1'], 'min_series_size': ['2']}
        first = grouped_gallery(self.db, q)
        self.assertEqual(first['items'][0]['series_size'], 2)
        second = grouped_gallery(self.db, {**q, 'cursor': [str(first['next_cursor'])]})
        self.assertEqual(second['items'][0]['id'], 3)
        self.assertNotIn('series_id', second['items'][0])
        self.assertIsNone(second['next_cursor'])
        self.assertEqual(gallery_series(self.db, q, 3)['total'], 0)

    def test_offsets_and_filename_fallback(self):
        stamp = datetime(2022, 3, 18, 9)
        self.assertEqual(capture_time('2022:03:18 10:00:00+01:00', ''), (stamp, 'utc'))
        self.assertEqual(capture_time(None, 'album/PXL_20220318_090000123.jpg'), (stamp, 'utc'))
        self.assertEqual(capture_time(None, 'IMG_20220318_090000.jpg'), (stamp, 'local'))
        self.assertEqual(capture_time('2022-03-18', 'photo.jpg'), (None, None))
        self.set_dates('2022-03-18T10:00:00+01:00', '2022-03-18T09:00:01Z', '2022-03-18T09:00:02')
        self.assertEqual(series_groups(self.db, series_rules({})), [])
        self.assertEqual(series_groups(self.db, series_rules({'min_series_size': ['2']})), [[1, 2]])
