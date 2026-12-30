"""Experimental, rebuildable Phase 3 index; leaves the main index untouched."""
from __future__ import annotations
import argparse, math, sqlite3, os, json, re
from contextlib import closing
from datetime import datetime
from pathlib import Path
from statistics import median
from PIL import Image, ImageOps

VERSION=1
SCHEMA="""CREATE TABLE IF NOT EXISTS features(
 sha256 TEXT PRIMARY KEY, version INTEGER NOT NULL, phash TEXT, dhash TEXT,
 captured TEXT, date_source TEXT, lat REAL, lon REAL, error TEXT);
CREATE INDEX IF NOT EXISTS features_location ON features(lat,lon);
CREATE INDEX IF NOT EXISTS features_time ON features(captured);"""
COS=[[math.cos(math.pi*(2*x+1)*u/64) for x in range(32)] for u in range(8)]
def bits(values): return f'{sum(int(v)<<i for i,v in enumerate(values)):016x}'
def fingerprints(im):
    gray=ImageOps.exif_transpose(im).convert('L')
    pixels=gray.resize((9,8),Image.Resampling.LANCZOS).tobytes()
    dh=bits(pixels[y*9+x]>pixels[y*9+x+1] for y in range(8) for x in range(8))
    g=gray.resize((32,32),Image.Resampling.LANCZOS).tobytes()
    tmp=[[sum(g[y*32+x]*COS[u][x] for x in range(32)) for u in range(8)] for y in range(32)]
    dct=[sum(tmp[y][u]*COS[v][y] for y in range(32)) for v in range(8) for u in range(8)]
    m=median(dct[1:]); ph=bits(i!=0 and v>m+1e-8 for i,v in enumerate(dct))
    return ph,dh
def hd(a,b): return (int(a,16)^int(b,16)).bit_count()
def gps_point(g):
    try:
        def dec(value,ref,allowed):
            ref=ref.decode() if isinstance(ref,bytes) else str(ref)
            if ref not in allowed: raise ValueError('GPS reference')
            d,m,s=map(float,value)
            if d<0 or not 0<=m<60 or not 0<=s<60: raise ValueError('GPS DMS')
            return (d+m/60+s/3600)*(-1 if ref in ('S','W') else 1)
        lat=dec(g[2],g[1],('N','S')); lon=dec(g[4],g[3],('E','W'))
        if -90<=lat<=90 and -180<=lon<=180: return lat,lon
    except (ValueError,TypeError,KeyError,OverflowError,ZeroDivisionError): pass
    return None,None

def image_gps(image):
    try:
        return gps_point(image.getexif().get_ifd(34853))
    except (ValueError, TypeError, KeyError, ZeroDivisionError):
        return None, None

def captured(value,path):
    if value:
        for pattern in ('%Y:%m:%d %H:%M:%S','%Y-%m-%d %H:%M:%S','%Y-%m-%dT%H:%M:%S'):
            try: return datetime.strptime(str(value)[:19],pattern).isoformat(),'EXIF/index'
            except ValueError: pass
    m=re.search(r'(?:PXL_|IMG_)(\d{8})_(\d{6})',path)
    if m:
        try: return datetime.strptime(m[1]+m[2],'%Y%m%d%H%M%S').isoformat(),'Dateiname (Zeitzone unbekannt)'
        except ValueError: pass
    return None,None
def distance(lat,lon,b_lat,b_lon):
    a,b=map(math.radians,(lat,b_lat)); dy=b-a; dx=math.radians(b_lon-lon)
    v=math.sin(dy/2)**2+math.cos(a)*math.cos(b)*math.sin(dx/2)**2
    return 6371000*2*math.asin(math.sqrt(min(1,max(0,v))))
def feature_path(path): return Path(path).resolve().parent/'analysis.sqlite'
def analyze(path,force=False):
    from .gallery import database,source
    path=Path(path).resolve()
    if not path.is_file(): raise FileNotFoundError(path)
    out=feature_path(path)
    if out.resolve()==path or (out.exists() and out.samefile(path)):
        raise ValueError('Index und Analyse-DB müssen verschieden sein')
    with closing(database(path)) as db, closing(sqlite3.connect(out,timeout=30)) as f:
        roots=[Path(r[0]).resolve() for r in db.execute('SELECT base_path FROM storage_roots')]
        if any(out.resolve().is_relative_to(root) for root in roots): raise ValueError('Analyse-DB darf nicht im Fotoarchiv liegen')
        f.execute('PRAGMA journal_mode=WAL'); f.executescript(SCHEMA)
        rows=db.execute("""SELECT a.id,c.sha256,a.capture_date,min(x.relative_path) path FROM assets a JOIN contents c ON c.id=a.content_id JOIN files x ON x.content_id=a.content_id AND x.kind='image' AND x.state='present' GROUP BY a.id ORDER BY a.id""").fetchall()
        counts={'processed':0,'skipped':0,'errors':0,'gps':0}
        known={r[0] for r in f.execute('SELECT sha256 FROM features WHERE version=? AND error IS NULL',(VERSION,))}
        for row in rows:
            sha=row['sha256']
            if sha in known and not force: counts['skipped']+=1; continue
            ph=dh=error=None; lat=lon=None; dt,ds=captured(row['capture_date'],row['path'])
            try:
                with Image.open(source(db,row['id'])) as im:
                    lat,lon=image_gps(im)
                    im.draft('RGB',(256,256)); ph,dh=fingerprints(im)
            except Exception as e: error=str(e); counts['errors']+=1
            counts['processed']+=1; counts['gps']+=int(lat is not None)
            f.execute('INSERT OR REPLACE INTO features VALUES(?,?,?,?,?,?,?,?,?)',(sha,VERSION,ph,dh,dt,ds,lat,lon,error))
            if counts['processed']%100==0: f.commit(); print(json.dumps(counts),flush=True)
        f.commit()
    return counts

def related(db,index_path,aid,mode='visual',threshold=8,radius=30,minutes=5,limit=120):
    """Anchor-based candidates, deliberately not permanent clustering."""
    out=feature_path(index_path)
    if not out.is_file(): return {'ready':False,'items':[],'reason':'Zuerst photolab.features scan ausführen.'}
    with closing(sqlite3.connect(out.as_uri()+'?mode=ro',uri=True)) as f:
        f.row_factory=sqlite3.Row
        rows={r['sha256']:dict(r) for r in f.execute('SELECT * FROM features WHERE version=?',(VERSION,))}
    assets=[dict(r) for r in db.execute("""SELECT a.id,c.sha256,min(x.relative_path) relative_path,a.capture_date FROM assets a JOIN contents c ON c.id=a.content_id JOIN files x ON x.content_id=a.content_id AND x.kind='image' AND x.state='present' GROUP BY a.id""")]
    anchor=next((x for x in assets if x['id']==aid),None)
    base=rows.get(anchor['sha256']) if anchor else None
    if not base: return {'ready':False,'items':[],'reason':'Bild noch nicht analysiert.'}
    if mode=='visual' and not base['phash'] or mode=='place' and base['lat'] is None or mode=='time' and not base['captured']:
        return {'ready':True,'anchor':base,'items':[],'reason':'Keine passenden Merkmale für dieses Bild.'}
    result=[]
    for a in assets:
        if a['id']==aid: continue
        x=rows.get(a['sha256'])
        if not x: continue
        gap=meters=ph=dh=None
        if base['phash'] and x['phash']: ph=hd(base['phash'],x['phash']); dh=hd(base['dhash'],x['dhash'])
        if base['captured'] and x['captured']: gap=abs((datetime.fromisoformat(x['captured'])-datetime.fromisoformat(base['captured'])).total_seconds())
        if base['lat'] is not None and x['lat'] is not None: meters=distance(base['lat'],base['lon'],x['lat'],x['lon'])
        if mode=='visual': score=ph; ok=ph is not None and ph<=threshold
        elif mode=='place': score=meters; ok=meters is not None and meters<=radius
        else: score=gap; ok=gap is not None and gap<=minutes*60
        if ok: result.append({**a,'phash_distance':ph,'dhash_distance':dh,'seconds':gap,'meters':meters,'lat':x['lat'],'lon':x['lon'],'score':score})
    result.sort(key=lambda x:(x['score'],x['id']))
    return {'ready':True,'anchor':base,'items':result[:limit],'total':len(result)}

def main():
    p=argparse.ArgumentParser(description='PhotoLab Phase 3 Merkmalsindex'); p.add_argument('--db',default=os.getenv('PHOTOLAB_DB','data/photolab.sqlite'))
    sub=p.add_subparsers(dest='command',required=True); s=sub.add_parser('scan'); s.add_argument('--force',action='store_true')
    calibration = sub.add_parser('calibrate', help='Beschriftete Bildpaare auswerten')
    calibration.add_argument('pairs', type=Path)
    calibration.add_argument('--threshold', type=int, default=8)
    calibration.add_argument('--sweep', action='store_true')
    a=p.parse_args()
    try:
        if a.command == 'scan':
            result = analyze(a.db, a.force)
        else:
            from .calibration import calibrate
            result = calibrate(a.db, a.pairs, a.threshold, a.sweep)
    except (ValueError, FileNotFoundError, sqlite3.Error) as error:
        p.error(str(error))
    print(json.dumps(result, indent=2))
if __name__=='__main__': main()
