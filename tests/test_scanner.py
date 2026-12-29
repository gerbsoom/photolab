import tempfile, unittest, shutil, zipfile
from pathlib import Path
from PIL import Image
from photolab.scanner import connect,scan,root_path,xmp

XML=b'''<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:lr="http://ns.adobe.com/lightroom/1.0/" xmlns:mm="http://ns.adobe.com/xap/1.0/mm/" mm:DerivedFrom="a.jpg"><dc:subject><rdf:Bag><rdf:li>mineral</rdf:li></rdf:Bag></dc:subject><lr:hierarchicalSubject><rdf:Bag><rdf:li>st|mineral</rdf:li></rdf:Bag></lr:hierarchicalSubject></rdf:Description></rdf:RDF></x:xmpmeta>'''
class ScannerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.base=Path(self.tmp.name); self.photos=self.base/'photos'; self.photos.mkdir(); self.db=connect(self.base/'db.sqlite'); self.db.execute('INSERT INTO storage_roots(label,base_path) VALUES(?,?)',('test',str(self.photos))); self.db.commit()
    def tearDown(self): self.db.close(); self.tmp.cleanup()
    def runscan(self,**kwargs): return scan(self.db,self.db.execute('SELECT * FROM storage_roots').fetchone(),**kwargs)
    def image(self): Image.new('RGB',(16,12),'green').save(self.photos/'a.jpg'); (self.photos/'a.xmp').write_bytes(XML)
    def test_move_duplicate_update(self):
        self.image(); self.assertEqual(self.runscan()['hashed'],2); aid=self.db.execute('SELECT id FROM assets').fetchone()[0]; self.assertEqual(self.runscan()['unchanged'],2)
        folder=self.photos/'new'; folder.mkdir(); (self.photos/'a.jpg').rename(folder/'b.jpg'); (self.photos/'a.xmp').rename(folder/'b.xmp'); self.assertEqual(self.runscan()['missing'],2); self.assertEqual(self.db.execute('SELECT id FROM assets').fetchone()[0],aid); self.assertEqual(self.db.execute('SELECT count(*) FROM asset_tags').fetchone()[0],2)
        shutil.copyfile(folder/'b.jpg',self.photos/'copy.jpg'); self.runscan(); self.assertEqual(self.db.execute('SELECT count(*) FROM assets').fetchone()[0],1)
        (folder/'b.xmp').write_bytes(XML.replace(b'mineral',b'quartz')); self.runscan(); self.assertEqual(self.db.execute('SELECT count(*) FROM asset_tags at JOIN tags t ON t.id=at.tag_id WHERE t.name="quartz"').fetchone()[0],1)
    def test_offline(self):
        self.image(); self.runscan(); self.photos.rename(self.base/'moved'); self.assertEqual(self.runscan()['status'],'offline'); self.assertEqual(self.db.execute("SELECT count(*) FROM files WHERE state='present'").fetchone()[0],2)
    def test_raw_and_explicit_sidecar(self):
        self.image(); (self.photos/'a.dng').write_bytes(b'fake raw'); (self.photos/'a.dng.xmp').write_bytes(XML); s=self.runscan(); self.assertEqual(s['excluded_raw'],1); self.assertEqual(s['orphan_sidecars'],1)
        self.db.execute('UPDATE storage_roots SET include_raw=1'); self.db.commit(); self.runscan(); self.assertEqual(self.db.execute('SELECT count(*) FROM pair_candidates').fetchone()[0],1); self.assertEqual(self.db.execute('SELECT count(*) FROM sidecars').fetchone()[0],2)
    def test_verify(self):
        self.image(); self.runscan(); self.assertEqual(self.runscan(verify=True)['hashed'],2)
    def test_root_overlap(self):
        with self.assertRaises(ValueError): root_path(self.db,self.photos)
    def test_xmp(self):
        m,t=xmp(XML); self.assertEqual(m['derived_from'],['a.jpg']); self.assertIn(('st|mineral','hierarchical'),t)
if __name__=='__main__': unittest.main()
