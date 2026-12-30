import sqlite3, unittest
from contextlib import closing
from PIL import Image, ImageDraw
import test_gallery
from photolab.features import fingerprints, hd, gps_point, distance, captured, analyze, related, feature_path
from photolab.gallery import gallery, tags, render

class Phase3Tests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_gallery.GalleryTests(); self.fixture.setUp()
        self.db=self.fixture.db; self.path=self.fixture.dbpath
    def tearDown(self): self.fixture.tearDown()
    def test_hash_and_gps(self):
        im=Image.new('RGB',(90,80),'white'); ImageDraw.Draw(im).rectangle((12,12,56,52),fill='black')
        a,b=fingerprints(im); self.assertEqual(len(a),16); self.assertEqual(hd(a,a),0)
        self.assertLess(hd(a,fingerprints(im.resize((180,160)))[0]),12)
        self.assertEqual(gps_point({1:'N',2:(50,30,0),3:'W',4:(7,15,0)}),(50.5,-7.25))
        self.assertEqual(gps_point({1:'?',2:(50,30,0),3:'W',4:(7,15,0)}),(None,None))
        self.assertAlmostEqual(distance(50,7,50.0001,7),11.12,places=1)
        self.assertEqual(captured(None,'PXL_20220318_173509846.jpg')[0],'2022-03-18T17:35:09')
    def test_analysis_and_related(self):
        r=analyze(self.path); self.assertEqual(r['processed'],3); self.assertEqual(r['errors'],0)
        self.assertEqual(analyze(self.path)['skipped'],3)
        aid=gallery(self.db,{'tag':['quartz']})['items'][0]['id']
        r=related(self.db,self.path,aid,threshold=64); self.assertEqual(r['total'],2)
        hashes=[x[0] for x in self.db.execute('SELECT c.sha256 FROM assets a JOIN contents c ON c.id=a.content_id ORDER BY a.id')]
        with closing(sqlite3.connect(feature_path(self.path))) as f:
            for i,sha in enumerate(hashes):
                f.execute('UPDATE features SET lat=?,lon=?,captured=? WHERE sha256=?',(50+i*.0001,7,'2022-03-18T17:35:0'+str(i),sha))
            f.commit()
        self.assertEqual(related(self.db,self.path,aid,'place',radius=30)['total'],2)
        self.assertEqual(related(self.db,self.path,aid,'time',minutes=1)['total'],2)
    def test_facets_and_full_resolution(self):
        filters={'scope':['search'],'tag':['mineral'],'limit':['1']}
        self.assertEqual(len(gallery(self.db,filters)['items']),1)
        results=tags(self.db,filters)
        self.assertEqual({r['name']:r['count'] for r in results},{'mineral':2,'quartz':1})
        aid=gallery(self.db,{'tag':['quartz']})['items'][0]['id']
        file=render(self.db,self.fixture.base/'cache',aid,'full')
        with Image.open(file) as im: self.assertEqual(im.size,(800,600))
    def test_capture_date_cursor(self):
        # close read transaction to see new test dates
        self.db.rollback()
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute("UPDATE assets SET capture_date=CASE id WHEN 1 THEN '2022:03:18 05:00:00' WHEN 2 THEN '2021-01-01 01:00:00' ELSE NULL END");writer.commit()
        self.db.execute('BEGIN')
        for order,expect in [('date_desc',[1,2,3]),('date_asc',[2,1,3])]:
            result=[]; cursor=None
            while True:
                q={'order':[order],'limit':['1']}
                if cursor is not None:q['cursor']=[str(cursor)]
                r=gallery(self.db,q); result.extend(x['id'] for x in r['items']);cursor=r['next_cursor']
                if cursor is None:break
            self.assertEqual(result,expect)
if __name__=='__main__': unittest.main()
