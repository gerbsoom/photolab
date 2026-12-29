from __future__ import annotations
import argparse, hashlib, json, os, sqlite3, sys, time, subprocess, shutil, stat
from pathlib import Path, PurePosixPath
from datetime import datetime, timezone
from collections import defaultdict
from xml.etree import ElementTree as ET
from PIL import Image, ExifTags

RAW = set('raw dng cr2 cr3 nef nrw arw srf sr2 raf rw2 orf pef srw rwl 3fr erf iiq mos mrw x3f'.split())
IMAGES = set('jpg jpeg png webp tif tiff bmp gif heic heif avif jxl'.split()) | RAW
NS = {'dc':'http://purl.org/dc/elements/1.1/', 'lr':'http://ns.adobe.com/lightroom/1.0/', 'rdf':'http://www.w3.org/1999/02/22-rdf-syntax-ns#', 'mm':'http://ns.adobe.com/xap/1.0/mm/', 'ref':'http://ns.adobe.com/xap/1.0/sType/ResourceRef#'}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS storage_roots(id INTEGER PRIMARY KEY, label TEXT NOT NULL, base_path TEXT NOT NULL UNIQUE, include_raw INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'new');
CREATE TABLE IF NOT EXISTS contents(id INTEGER PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE, size INTEGER NOT NULL, metadata_json TEXT NOT NULL DEFAULT '{}', metadata_error TEXT);
CREATE TABLE IF NOT EXISTS assets(id INTEGER PRIMARY KEY, content_id INTEGER NOT NULL UNIQUE REFERENCES contents(id), capture_date TEXT, width INTEGER, height INTEGER);
CREATE TABLE IF NOT EXISTS scan_runs(id INTEGER PRIMARY KEY, root_id INTEGER REFERENCES storage_roots(id), started TEXT NOT NULL, finished TEXT, status TEXT NOT NULL, stats_json TEXT);
CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY, root_id INTEGER NOT NULL REFERENCES storage_roots(id), relative_path TEXT NOT NULL, path_key TEXT NOT NULL, parent_path TEXT NOT NULL, extension TEXT NOT NULL, kind TEXT NOT NULL, content_id INTEGER NOT NULL REFERENCES contents(id), size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, ctime_ns INTEGER NOT NULL, last_seen_scan INTEGER REFERENCES scan_runs(id), state TEXT NOT NULL DEFAULT 'present', UNIQUE(root_id,path_key));
CREATE TABLE IF NOT EXISTS tags(id INTEGER PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, UNIQUE(name,kind));
CREATE TABLE IF NOT EXISTS content_tags(content_id INTEGER REFERENCES contents(id), tag_id INTEGER REFERENCES tags(id), PRIMARY KEY(content_id,tag_id));
CREATE TABLE IF NOT EXISTS sidecars(sidecar_file_id INTEGER REFERENCES files(id), image_file_id INTEGER REFERENCES files(id), method TEXT NOT NULL, PRIMARY KEY(sidecar_file_id,image_file_id));
CREATE TABLE IF NOT EXISTS pair_candidates(jpeg_file_id INTEGER REFERENCES files(id), raw_file_id INTEGER REFERENCES files(id), PRIMARY KEY(jpeg_file_id,raw_file_id));
CREATE TABLE IF NOT EXISTS scan_errors(id INTEGER PRIMARY KEY, scan_id INTEGER REFERENCES scan_runs(id), path TEXT, message TEXT);
CREATE INDEX IF NOT EXISTS files_content ON files(content_id,state);
CREATE INDEX IF NOT EXISTS files_parent ON files(root_id,parent_path,state);
CREATE INDEX IF NOT EXISTS files_scan ON files(root_id,last_seen_scan,state);
CREATE INDEX IF NOT EXISTS tags_name_nocase ON tags(name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS tags_reverse ON content_tags(tag_id,content_id);
CREATE INDEX IF NOT EXISTS sidecars_image ON sidecars(image_file_id);
CREATE INDEX IF NOT EXISTS assets_date ON assets(capture_date,id);
CREATE VIEW IF NOT EXISTS asset_tag_sources AS
 SELECT a.id asset_id, ct.tag_id, f.id source_file_id, 'embedded' source FROM assets a JOIN files f ON f.content_id=a.content_id AND f.kind='image' AND f.state='present' JOIN content_tags ct ON ct.content_id=a.content_id
 UNION ALL
 SELECT a.id, ct.tag_id, s.sidecar_file_id, s.method FROM sidecars s JOIN files f ON f.id=s.image_file_id AND f.state='present' JOIN assets a ON a.content_id=f.content_id JOIN files x ON x.id=s.sidecar_file_id AND x.state='present' JOIN content_tags ct ON ct.content_id=x.content_id;
CREATE VIEW IF NOT EXISTS asset_tags AS SELECT DISTINCT asset_id,tag_id FROM asset_tag_sources;
'''

def now(): return datetime.now(timezone.utc).isoformat()
def dump(x): return json.dumps(x,ensure_ascii=False,default=str)
def connect(path):
    p=Path(path).expanduser().resolve(); p.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(p,timeout=30); db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON'); db.execute('PRAGMA journal_mode=WAL'); db.execute('PRAGMA busy_timeout=30000')
    version=db.execute('PRAGMA user_version').fetchone()[0]
    if version not in (0,1): raise ValueError(f'Unsupported schema version {version}')
    db.executescript(SCHEMA); db.execute('PRAGMA user_version=1'); db.commit(); return db

def xmp(data):
    if isinstance(data,str): data=data.encode('utf-8')
    if len(data)>16*1024*1024: raise ValueError('XMP exceeds 16 MiB')
    if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper() or b'\x00' in data: raise ValueError('Unsupported XML encoding or DTD')
    tree=ET.fromstring(data); tags=[]
    for key,kind in [('dc:subject','flat'),('lr:hierarchicalSubject','hierarchical')]:
        for elem in tree.findall('.//'+key,NS):
            for li in elem.findall('.//rdf:li',NS):
                if li.text and li.text.strip(): tags.append((li.text.strip(),kind))
    derived=[]; attr='{'+NS['mm']+'}DerivedFrom'
    for elem in tree.iter():
        if elem.get(attr): derived.append(elem.get(attr))
        if elem.tag==attr:
            if elem.text and elem.text.strip(): derived.append(elem.text.strip())
            for child in elem.iter():
                for key in ('filePath','documentID'):
                    if key=='filePath' and child.get('{'+NS['ref']+'}'+key): derived.append(child.get('{'+NS['ref']+'}'+key))
                if child.tag=='{'+NS['ref']+'}filePath' and child.text: derived.append(child.text.strip())
    return {'derived_from':derived}, sorted(set(tags))

def extract(path,kind,exiftool=None):
    if kind=='xmp':
        with path.open('rb') as f: data=f.read(16*1024*1024+1)
        meta,tags=xmp(data); return meta,tags,None
    meta={}; tags=[]; errors=[]
    try:
        with Image.open(path) as im:
            meta.update(width=im.width,height=im.height,format=im.format)
            ex=im.getexif(); values={ExifTags.TAGS.get(k,str(k)):v for k,v in ex.items()}
            try: values.update({ExifTags.TAGS.get(k,str(k)):v for k,v in ex.get_ifd(34665).items()})
            except Exception: pass
            for key in ('DateTimeOriginal','DateTimeDigitized','DateTime','Make','Model','Orientation','ExposureTime','FNumber','ISOSpeedRatings','FocalLength','LensModel','ImageDescription'):
                if key in values: meta[key]=str(values[key])
            try:
                gps=ex.get_ifd(34853)
                if gps: meta['GPS']={ExifTags.GPSTAGS.get(k,str(k)):str(v) for k,v in gps.items()}
            except Exception: pass
            raw=im.info.get('xmp') or im.info.get('XML:com.adobe.xmp')
            if raw:
                try: xm,tags=xmp(raw); meta['xmp']=xm
                except Exception as e: errors.append('Embedded XMP: '+str(e))
    except Exception as e: errors.append('Pillow: '+str(e))
    if exiftool:
        try:
            result=subprocess.run([exiftool,'-j','-n','-G1','-EXIF:All','-XMP:All','-ImageWidth','-ImageHeight',str(path)],capture_output=True,check=True,timeout=60)
            ext=json.loads(result.stdout)[0]; meta['exiftool']=ext
            for key in ('DateTimeOriginal','CreateDate','ImageWidth','ImageHeight'):
                val=next((v for k,v in ext.items() if k.endswith(':'+key)),None)
                if val is not None: meta[{'ImageWidth':'width','ImageHeight':'height'}.get(key,key)]=val
            for key,kind2 in [('XMP-dc:Subject','flat'),('XMP-lr:HierarchicalSubject','hierarchical')]:
                vals=ext.get(key,[]); vals=vals if isinstance(vals,list) else [vals]; tags.extend((str(v),kind2) for v in vals if v)
        except Exception as e: errors.append('ExifTool: '+str(e))
    return meta,sorted(set(tags)), '; '.join(errors) or None

def hash_file(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def is_link(path):
    if path.is_symlink(): return True
    if os.name=='nt':
        try: return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        except OSError: return False
    return False

def signature(st): return (st.st_size,st.st_mtime_ns,st.st_ctime_ns)
def key(path): return path.casefold() if os.name=='nt' else path

def overlap(a,b):
    return a==b or a in b.parents or b in a.parents

def root_path(db,path,exclude=None):
    p=Path(path).expanduser().resolve(strict=True)
    if not p.is_dir(): raise ValueError('Root must be a directory')
    for r in db.execute('SELECT * FROM storage_roots'):
        if r['id']!=exclude and overlap(p,Path(r['base_path']).resolve()): raise ValueError('Overlapping storage roots are not supported')
    dbpath=Path(db.execute('PRAGMA database_list').fetchone()[2]).resolve()
    if p==dbpath or p in dbpath.parents: raise ValueError('Place the index database outside the photo root')
    return str(p)

def store_content(db,path,kind,sha,size,exiftool,refresh):
    row=db.execute('SELECT * FROM contents WHERE sha256=?',(sha,)).fetchone()
    if row and not refresh: return row['id'],row['metadata_error']
    try: meta,tags,error=extract(path,kind,exiftool)
    except Exception as e: meta,tags,error={},[],str(e)
    # Never discard previously valid metadata on an unsuccessful re-extraction.
    if row and error and not meta and not tags: return row['id'],error
    db.execute('INSERT INTO contents(sha256,size,metadata_json,metadata_error) VALUES(?,?,?,?) ON CONFLICT(sha256) DO UPDATE SET metadata_json=excluded.metadata_json,metadata_error=excluded.metadata_error',(sha,size,dump(meta),error))
    cid=db.execute('SELECT id FROM contents WHERE sha256=?',(sha,)).fetchone()[0]
    db.execute('DELETE FROM content_tags WHERE content_id=?',(cid,))
    for name,tagkind in tags:
        db.execute('INSERT OR IGNORE INTO tags(name,kind) VALUES(?,?)',(name,tagkind))
        db.execute('INSERT OR IGNORE INTO content_tags SELECT ?,id FROM tags WHERE name=? AND kind=?',(cid,name,tagkind))
    if kind=='image':
        date=meta.get('DateTimeOriginal') or meta.get('DateTimeDigitized') or meta.get('CreateDate') or meta.get('DateTime')
        db.execute('INSERT INTO assets(content_id,capture_date,width,height) VALUES(?,?,?,?) ON CONFLICT(content_id) DO UPDATE SET capture_date=excluded.capture_date,width=excluded.width,height=excluded.height',(cid,date,meta.get('width'),meta.get('height')))
    return cid,error

def rebuild_links(db,rid):
    db.execute('DELETE FROM sidecars WHERE sidecar_file_id IN (SELECT id FROM files WHERE root_id=?)',(rid,))
    db.execute('DELETE FROM pair_candidates WHERE jpeg_file_id IN (SELECT id FROM files WHERE root_id=?)',(rid,))
    dirs=defaultdict(list)
    for r in db.execute("SELECT f.*,c.metadata_json FROM files f JOIN contents c ON c.id=f.content_id WHERE root_id=? AND state='present'",(rid,)): dirs[key(r['parent_path'])].append(r)
    orphan=ambiguous=0
    for rows in dirs.values():
        names=defaultdict(list); stems=defaultdict(list)
        for r in rows:
            if r['kind']=='image':
                p=PurePosixPath(r['relative_path']); names[key(p.name)].append(r); stems[key(p.stem)].append(r)
        for group in stems.values():
            for j in group:
                if j['extension'] in ('jpg','jpeg'):
                    for raw in group:
                        if raw['extension'] in RAW: db.execute('INSERT OR IGNORE INTO pair_candidates VALUES(?,?)',(j['id'],raw['id']))
        for r in rows:
            if r['kind']!='xmp': continue
            base=PurePosixPath(r['relative_path']).stem
            targets=names.get(key(base),[]); method='exact_filename'
            if not targets and PurePosixPath(base).suffix.lower().lstrip('.') in IMAGES:
                orphan+=1; continue # explicit format sidecar must not attach to another format
            if not targets:
                targets=stems.get(key(base),[]); method='same_stem'
                derived=json.loads(r['metadata_json']).get('derived_from',[])
                preferred=[t for t in targets if key(PurePosixPath(t['relative_path']).name) in {key(PurePosixPath(d.replace('\\','/')).name) for d in derived}]
                if preferred: targets=preferred; method='derived_from'
                elif len(targets)>1: method='ambiguous_shared'; ambiguous+=1
            if not targets: orphan+=1
            for t in targets: db.execute('INSERT INTO sidecars VALUES(?,?,?)',(r['id'],t['id'],method))
    return orphan,ambiguous

def scan(db,root,verify=False,refresh=False,exiftool=None):
    rid=root['id']; base=Path(root['base_path']); stats=dict(seen=0,hashed=0,unchanged=0,metadata_warnings=0,errors=0,excluded_raw=0,missing=0,orphan_sidecars=0,ambiguous_sidecars=0)
    sid=db.execute('INSERT INTO scan_runs(root_id,started,status) VALUES(?,?,?)',(rid,now(),'running')).lastrowid; db.commit()
    def err(path,e):
        stats['errors']+=1; db.execute('INSERT INTO scan_errors(scan_id,path,message) VALUES(?,?,?)',(sid,str(path),str(e)))
    if not base.is_dir():
        err(base,'Root unavailable'); status='offline'
    else:
        status='complete'; started=time.monotonic()
        try:
            db.execute('BEGIN IMMEDIATE')
            for directory,subdirs,filenames in os.walk(base,onerror=lambda e:err(getattr(e,'filename',base),e),followlinks=False):
                subdirs[:]=sorted(d for d in subdirs if not is_link(Path(directory)/d))
                for name in sorted(filenames):
                    path=Path(directory)/name; ext=path.suffix.lower().lstrip('.')
                    if ext not in IMAGES and ext!='xmp': continue
                    if is_link(path): continue
                    rel=path.relative_to(base).as_posix(); pk=key(rel)
                    if ext in RAW and not root['include_raw']:
                        stats['excluded_raw']+=1; db.execute("UPDATE files SET state='excluded',last_seen_scan=? WHERE root_id=? AND path_key=?",(sid,rid,pk)); continue
                    try:
                        st=path.stat();
                        if not stat.S_ISREG(st.st_mode): continue
                        kind='xmp' if ext=='xmp' else 'image'; stats['seen']+=1
                        old=db.execute('SELECT * FROM files WHERE root_id=? AND path_key=?',(rid,pk)).fetchone()
                        if old and old['state']=='present' and signature(st)==(old['size'],old['mtime_ns'],old['ctime_ns']) and not verify and not refresh:
                            db.execute("UPDATE files SET relative_path=?,parent_path=?,last_seen_scan=?,state='present' WHERE id=?",(rel,str(PurePosixPath(rel).parent),sid,old['id'])); stats['unchanged']+=1
                        else:
                            sha=hash_file(path); stats['hashed']+=1
                            if signature(path.stat())!=signature(st): raise OSError('File changed during hashing')
                            db.execute('SAVEPOINT one_file')
                            try:
                                cid,warning=store_content(db,path,kind,sha,st.st_size,exiftool,refresh)
                                if signature(path.stat())!=signature(st): raise OSError('File changed during metadata extraction')
                                db.execute('''INSERT INTO files(root_id,relative_path,path_key,parent_path,extension,kind,content_id,size,mtime_ns,ctime_ns,last_seen_scan,state) VALUES(?,?,?,?,?,?,?,?,?,?,?,'present') ON CONFLICT(root_id,path_key) DO UPDATE SET relative_path=excluded.relative_path,parent_path=excluded.parent_path,extension=excluded.extension,kind=excluded.kind,content_id=excluded.content_id,size=excluded.size,mtime_ns=excluded.mtime_ns,ctime_ns=excluded.ctime_ns,last_seen_scan=excluded.last_seen_scan,state='present' ''',(rid,rel,pk,str(PurePosixPath(rel).parent),ext,kind,cid,*signature(st),sid))
                                db.execute('RELEASE one_file')
                            except Exception:
                                db.execute('ROLLBACK TO one_file'); db.execute('RELEASE one_file'); raise
                            if warning:
                                stats['metadata_warnings']+=1; db.execute('INSERT INTO scan_errors(scan_id,path,message) VALUES(?,?,?)',(sid,rel,'Metadata: '+warning))
                    except (OSError,ValueError) as e: err(rel,e)
                    if stats['seen'] and stats['seen']%250==0: print(f"[{root['label']}] {stats['seen']} files / {stats['hashed']} hashed / {time.monotonic()-started:.1f}s",file=sys.stderr)
            if stats['errors']: status='partial'
            else:
                stats['missing']=db.execute("UPDATE files SET state='missing' WHERE root_id=? AND state='present' AND last_seen_scan<>?",(rid,sid)).rowcount
            stats['orphan_sidecars'],stats['ambiguous_sidecars']=rebuild_links(db,rid)
        except BaseException:
            db.rollback(); db.execute("UPDATE scan_runs SET status='aborted',finished=?,stats_json=? WHERE id=?",(now(),dump(stats),sid)); db.commit(); raise
    db.execute('UPDATE storage_roots SET status=? WHERE id=?',(status,rid)); db.execute('UPDATE scan_runs SET status=?,finished=?,stats_json=? WHERE id=?',(status,now(),dump(stats),sid)); db.commit()
    return {'root':rid,'status':status,**stats}

def main(argv=None):
    p=argparse.ArgumentParser(description='PhotoLab read-only photo scanner'); p.add_argument('--db',default=os.environ.get('PHOTOLAB_DB','data/photolab.sqlite')); sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('add-root'); a.add_argument('path'); a.add_argument('--label'); a.add_argument('--include-raw',action='store_true')
    a=sub.add_parser('relocate-root'); a.add_argument('id',type=int); a.add_argument('path')
    a=sub.add_parser('set-raw'); a.add_argument('id',type=int); a.add_argument('mode',choices=['include','exclude'])
    for cmd in ('scan','verify'):
        a=sub.add_parser(cmd); a.add_argument('--root',type=int); a.add_argument('--refresh-metadata',action='store_true'); a.add_argument('--exiftool',nargs='?',const='exiftool')
    sub.add_parser('status'); a=sub.add_parser('errors'); a.add_argument('--scan',type=int)
    a=sub.add_parser('search'); a.add_argument('tags',nargs='*'); a.add_argument('--root',type=int); a.add_argument('--folder'); a.add_argument('--after',type=int,default=0); a.add_argument('--limit',type=int,default=50)
    args=p.parse_args(argv); db=connect(args.db)
    try:
        cmd=args.command
        if cmd=='add-root':
            path=root_path(db,args.path); rid=db.execute('INSERT INTO storage_roots(label,base_path,include_raw) VALUES(?,?,?)',(args.label or Path(path).name or path,path,int(args.include_raw))).lastrowid; db.commit(); print(dump({'id':rid,'path':path})); return 0
        if cmd in ('relocate-root','set-raw'):
            if not db.execute('SELECT 1 FROM storage_roots WHERE id=?',(args.id,)).fetchone(): raise ValueError('Unknown root')
            if cmd=='relocate-root': db.execute("UPDATE storage_roots SET base_path=?,status='relocated' WHERE id=?",(root_path(db,args.path,args.id),args.id))
            else: db.execute("UPDATE storage_roots SET include_raw=?,status='needs_scan' WHERE id=?",(int(args.mode=='include'),args.id))
            db.commit(); return 0
        if cmd in ('scan','verify'):
            roots=list(db.execute('SELECT * FROM storage_roots WHERE (? IS NULL OR id=?) ORDER BY id',(args.root,args.root)))
            if not roots: raise ValueError('No matching roots; use add-root first')
            exe=shutil.which(args.exiftool) if args.exiftool else None
            if args.exiftool and not exe: raise ValueError('ExifTool executable not found')
            result=[scan(db,r,cmd=='verify' or r['status']=='relocated',args.refresh_metadata,exe) for r in roots]; print(json.dumps(result,ensure_ascii=False,indent=2)); return int(any(r['status']!='complete' for r in result))
        if cmd=='status':
            out={'roots':[dict(r) for r in db.execute('SELECT * FROM storage_roots')], 'files':[dict(r) for r in db.execute('SELECT root_id,kind,state,count(*) count,sum(size) bytes FROM files GROUP BY root_id,kind,state')], 'unique_present_images':db.execute("SELECT count(DISTINCT content_id) FROM files WHERE kind='image' AND state='present'").fetchone()[0], 'duplicate_contents':db.execute("SELECT count(*) FROM (SELECT content_id FROM files WHERE kind='image' AND state='present' GROUP BY content_id HAVING count(*)>1)").fetchone()[0], 'pair_candidates':db.execute('SELECT count(*) FROM pair_candidates').fetchone()[0], 'tags':db.execute('SELECT count(DISTINCT tag_id) FROM asset_tags').fetchone()[0], 'recent_scans':[dict(r) for r in db.execute('SELECT * FROM scan_runs ORDER BY id DESC LIMIT 10')]}; print(json.dumps(out,ensure_ascii=False,indent=2)); return 0
        if cmd=='errors':
            print(json.dumps([dict(r) for r in db.execute('SELECT * FROM scan_errors WHERE scan_id=coalesce(?,(SELECT max(id) FROM scan_runs))',(args.scan,))],ensure_ascii=False,indent=2)); return 0
        if cmd=='search':
            if not 1<=args.limit<=1000: raise ValueError('limit must be 1..1000')
            folder=args.folder.replace('\\','/').strip('/') if args.folder else None
            # Escape SQL LIKE wildcards in literal folder names.
            prefix=key(folder).replace('!','!!').replace('%','!%').replace('_','!_')+'/%' if folder else None
            where=["a.id>?", "EXISTS (SELECT 1 FROM files f WHERE f.content_id=a.content_id AND f.kind='image' AND f.state='present' AND (? IS NULL OR f.root_id=?) AND (? IS NULL OR f.path_key LIKE ? ESCAPE '!'))"]
            params=[args.after,args.root,args.root,prefix,prefix]
            for tag in args.tags:
                where.append('''(EXISTS (SELECT 1 FROM tags t JOIN content_tags ct ON ct.tag_id=t.id WHERE t.name=? COLLATE NOCASE AND ct.content_id=a.content_id) OR EXISTS (SELECT 1 FROM files f JOIN sidecars s ON s.image_file_id=f.id JOIN files x ON x.id=s.sidecar_file_id AND x.state='present' JOIN content_tags ct ON ct.content_id=x.content_id JOIN tags t ON t.id=ct.tag_id WHERE f.content_id=a.content_id AND f.state='present' AND t.name=? COLLATE NOCASE))'''); params.extend([tag,tag])
            rows=db.execute('SELECT a.*,c.sha256 FROM assets a JOIN contents c ON c.id=a.content_id WHERE '+' AND '.join(where)+' ORDER BY a.id LIMIT ?',(*params,args.limit)).fetchall()
            out=[]
            for r in rows:
                d=dict(r); d['paths']=[dict(x) for x in db.execute("SELECT root_id,relative_path FROM files WHERE content_id=? AND kind='image' AND state='present' ORDER BY root_id,relative_path",(r['content_id'],))]; d['tags']=[dict(x) for x in db.execute('SELECT t.name,t.kind FROM asset_tags at JOIN tags t ON t.id=at.tag_id WHERE at.asset_id=? ORDER BY t.kind,t.name',(r['id'],))]; out.append(d)
            print(json.dumps({'items':out,'next_after':out[-1]['id'] if len(out)==args.limit else None},ensure_ascii=False,indent=2)); return 0
    except (ValueError,OSError,sqlite3.Error) as e: print(f'Error: {e}',file=sys.stderr); return 2
    finally: db.close()

if __name__=='__main__':
    try: sys.exit(main())
    except KeyboardInterrupt: print('Interrupted; active scan rolled back.',file=sys.stderr); sys.exit(130)
