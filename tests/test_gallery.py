import json, tempfile, time, unittest, threading, urllib.request, urllib.error
from pathlib import Path
from PIL import Image
from photolab.scanner import connect, scan
from photolab.gallery import database, gallery, detail, tags, folders, render, Handler, ThreadingHTTPServer

XMP='''<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:dc="http://purl.org/dc/elements/1.1/"><rdf:Description><dc:subject><rdf:Bag>{}</rdf:Bag></dc:subject></rdf:Description></rdf:RDF>'''
class GalleryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.base=Path(self.temp.name); self.root=self.base/'photos'; self.root.mkdir(); self.dbpath=self.base/'index.sqlite'
        writer=connect(self.dbpath)
        writer.execute('INSERT INTO storage_roots(label,base_path) VALUES(?,?)',('Archiv',str(self.root))); writer.commit()
        for i, words in enumerate([['mineral','quartz'],['mineral'],['forest']]):
            folder=self.root/('2022' if i<2 else '20220'); folder.mkdir(exist_ok=True)
            p=folder/f'{i}.jpg'; Image.new('RGB',(800+i,600),(10*i,20,30)).save(p)
            p.with_suffix('.xmp').write_text(XMP.format(''.join(f'<rdf:li>{t}</rdf:li>' for t in words)))
        scan(writer,writer.execute('SELECT * FROM storage_roots').fetchone()); writer.close()
        self.db=database(self.dbpath)
    def tearDown(self):
        self.db.close(); self.temp.cleanup()
    def test_filters_cursor(self):
        self.assertEqual(gallery(self.db,{'tag':['mineral','quartz']})['total'],1)
        self.assertEqual(gallery(self.db,{'tag':['mineral','forest'],'mode':['or']})['total'],3)
        self.assertEqual(gallery(self.db,{'tag':['mineral'],'exclude':['quartz']})['total'],1)
        self.assertEqual(gallery(self.db,{'root':['1'],'folder':['2022']})['total'],2)
        first=gallery(self.db,{'limit':['1']}); second=gallery(self.db,{'limit':['1'],'cursor':[str(first['next_cursor'])]})
        self.assertNotEqual(first['items'][0]['id'],second['items'][0]['id'])
        self.assertEqual(first['total'],second['total'])
        self.assertEqual(len(folders(self.db,{'root':['1']})),2)
    def test_detail_thumb_and_cache(self):
        aid=gallery(self.db,{'tag':['quartz']})['items'][0]['id']
        d=detail(self.db,aid); self.assertEqual(len(d['sidecars']),1); self.assertEqual(len(d['tags']),2)
        self.assertEqual(tags(self.db,{'q':['mineral']})[0]['count'],2)
        cache=self.base/'cache'; p=render(self.db,cache,aid,'thumb')
        with Image.open(p) as im: self.assertEqual(max(im.size),320)
        stamp=p.stat().st_mtime_ns
        self.assertEqual(render(self.db,cache,aid,'thumb').stat().st_mtime_ns,stamp)
        (self.root/'2022'/'0.jpg').unlink()
        self.assertEqual(render(self.db,cache,aid,'thumb'),p)
        with self.assertRaises(FileNotFoundError): render(self.db,cache,aid,'preview')
    def test_http(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        server.allowed_hosts = {'127.0.0.1', 'localhost'}
        server.db_path=self.dbpath; server.cache=self.base/'cache'
        t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
        base=f'http://127.0.0.1:{server.server_port}'
        try:
            with urllib.request.urlopen(base+'/') as r: self.assertIn(b'PhotoLab',r.read())
            with urllib.request.urlopen(base+'/api/gallery?tag=mineral&tag=quartz') as r: d=json.load(r)
            aid=d['items'][0]['id']; self.assertEqual(d['total'],1)
            with urllib.request.urlopen(base+f'/api/thumb/{aid}') as r: self.assertEqual(r.headers['Content-Type'],'image/jpeg')
            with urllib.request.urlopen(base+f'/api/detail/{aid}') as r: self.assertEqual(json.load(r)['id'],aid)
            with urllib.request.urlopen(base+f'/api/full/{aid}') as r:
                with Image.open(r) as im: self.assertEqual(im.size,(800,600))
            with urllib.request.urlopen(base+f'/api/related/{aid}') as r: self.assertFalse(json.load(r)['ready'])
            with self.assertRaises(urllib.error.HTTPError) as missing:
                urllib.request.urlopen(base+'/../../index.sqlite')
            with missing.exception as r: self.assertEqual(r.code,404)
        finally: server.shutdown(); server.server_close(); t.join()

if __name__=='__main__': unittest.main()
