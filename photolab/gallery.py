"""Local read-only gallery for the Phase 1 SQLite index."""
from __future__ import annotations
import argparse, json, os, sqlite3, threading, time, webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit, parse_qs
from PIL import Image, ImageOps
from . import findspots, groups, tours
from .features import image_gps
from .series import series_groups, series_rules

WEB = Path(__file__).with_name('web')
SIZES = {'thumb': 320, 'preview': 1600}
RENDER_SLOTS = threading.BoundedSemaphore(3)
STATIC = {
    '/': ('index.html', 'text/html'),
    '/style.css': ('style.css', 'text/css'),
    '/app.js': ('app.js', 'application/javascript'),
    '/findspots.js': ('findspots.js', 'application/javascript'),
    '/photo-map.js': ('photo-map.js', 'application/javascript'),
    '/tours.js': ('tours.js', 'application/javascript'),
    '/leaflet/leaflet.js': ('leaflet/leaflet.js', 'application/javascript'),
    '/leaflet/leaflet.css': ('leaflet/leaflet.css', 'text/css'),
}
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; "
    "style-src 'self'; script-src 'self'; frame-ancestors 'none'"
)
GALLERY_FIELDS = 'a.id,a.width,a.height,a.capture_date,f.relative_path,f.extension,f.root_id'
GALLERY_SCOPE = ' FROM scope s JOIN assets a ON a.content_id=s.content_id JOIN files f ON f.id=s.file_id WHERE '
GALLERY_DATE = "datetime(trim(replace(substr(a.capture_date,1,10),':','-')||' '||substr(a.capture_date,12,8)))"

def database(path):
    db = sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro', uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA query_only=ON')
    db.execute('BEGIN')
    return db

def asdicts(rows): return [dict(r) for r in rows]

def arg(q,name,default=''): return q.get(name,[default])[0]

def folder_prefix(folder):
    folder=folder.replace('\\','/').strip('/')
    if any(p in ('.','..') for p in folder.split('/')): raise ValueError('Ungültiger Ordner')
    return (folder.casefold() if os.name=='nt' else folder)+'/'

def selection(q):
    clauses=["f.kind='image'", "f.state='present'"]
    p=[]
    root=arg(q,'root')
    if root: clauses.append('f.root_id=?'); p.append(int(root))
    folder=arg(q,'folder')
    if folder:
        prefix=folder_prefix(folder); clauses.append("substr(f.path_key,1,?)=?"); p.extend([len(prefix),prefix])
    name=arg(q,'name').strip()
    if name:
        clauses.append("f.relative_path LIKE ? ESCAPE '!'"); p.append('%'+name.replace('!','!!').replace('%','!%').replace('_','!_')+'%')
    cte='WITH scope AS (SELECT f.content_id, min(f.id) file_id FROM files f WHERE '+' AND '.join(clauses)+' GROUP BY f.content_id)'
    conditions=[]; filters=[]
    # Intersect tag-matched content IDs. Match global tag semantics of Phase 1.
    def match(tag):
        filters.extend([tag,tag])
        return """a.content_id IN (
            SELECT ct.content_id FROM tags t JOIN content_tags ct ON ct.tag_id=t.id
            JOIN assets aa ON aa.content_id=ct.content_id WHERE t.name=? COLLATE NOCASE
            UNION SELECT f.content_id FROM tags t JOIN content_tags ct ON ct.tag_id=t.id
            JOIN files x ON x.content_id=ct.content_id AND x.state='present'
            JOIN sidecars s ON s.sidecar_file_id=x.id
            JOIN files f ON f.id=s.image_file_id AND f.state='present'
            WHERE t.name=? COLLATE NOCASE)"""
    tags=list(dict.fromkeys(t.strip() for t in q.get('tag',[]) if t.strip()))
    excluded=list(dict.fromkeys(t.strip() for t in q.get('exclude',[]) if t.strip()))
    if len(tags)+len(excluded)>25: raise ValueError('Maximal 25 Tag-Filter')
    if tags: conditions.append('('+(' OR ' if arg(q,'mode')=='or' else ' AND ').join(match(t) for t in tags)+')')
    conditions.extend('NOT ('+match(t)+')' for t in excluded)
    return cte, p+filters, ' AND '.join(conditions) or '1=1'

def gallery(db,q):
    cte,p,where=selection(q)
    limit=min(180,max(1,int(arg(q,'limit','120'))))
    order=arg(q,'order','desc')
    reverse=order not in ('asc','date_asc')
    cursor=arg(q,'cursor')
    base=GALLERY_SCOPE+where
    total=db.execute(cte+' SELECT count(*)'+base,p).fetchone()[0]
    extra=''; args=list(p)
    op='<' if reverse else '>'
    direction='DESC' if reverse else 'ASC'
    sort='a.id '+direction
    if order in ('date_desc','date_asc'):
        # Compare local timestamps as stored in the index, with unknown dates last.
        fallback="''" if reverse else "'~'"
        date=f'coalesce({GALLERY_DATE},{fallback})'
        sort=f'{date} {direction}, a.id {direction}'
        if cursor:
            previous=db.execute(f'SELECT {date} FROM assets a WHERE id=?',(int(cursor),)).fetchone()
            if previous is None: raise ValueError('Cursor nicht mehr vorhanden')
            extra=f' AND ({date},a.id) {op} (?,?)'
            args.extend([previous[0],int(cursor)])
    elif cursor:
        extra=f' AND a.id {op} ?'
        args.append(int(cursor))
    rows=asdicts(db.execute(cte+' SELECT '+GALLERY_FIELDS+base+extra+' ORDER BY '+sort+' LIMIT ?',args+[limit+1]))
    more=len(rows)>limit; rows=rows[:limit]
    return {'items':rows,'total':total,'next_cursor':rows[-1]['id'] if more else None}


def matching_photos(db, q):
    cte, params, where = selection(q)
    order = arg(q, 'order', 'desc')
    direction = 'ASC' if order in ('asc', 'date_asc') else 'DESC'
    sort = f'a.id {direction}'
    if order in ('date_desc', 'date_asc'):
        sort = f'{GALLERY_DATE} {direction} NULLS LAST, {sort}'
    return asdicts(db.execute(cte + ' SELECT ' + GALLERY_FIELDS + GALLERY_SCOPE + where + ' ORDER BY ' + sort, params))


def photo_page(items, q):
    limit = min(180, max(1, int(arg(q, 'limit', '120'))))
    start = 0
    if cursor := arg(q, 'cursor'):
        anchor = int(cursor)
        for index, item in enumerate(items):
            if item['id'] == anchor:
                start = index + 1
                break
        else:
            raise ValueError('Cursor nicht mehr vorhanden. Bitte die Ansicht aktualisieren.')
    page = items[start:start + limit]
    next_cursor = page[-1]['id'] if start + limit < len(items) else None
    return {'items': page, 'next_cursor': next_cursor}


def grouped_gallery(db, q):
    groups = series_groups(db, series_rules(q))
    photos = {photo['id']: photo for photo in matching_photos(db, q)}
    cards = dict(photos)
    for group in groups:
        matches = [cards.pop(asset_id) for asset_id in group if asset_id in cards]
        if matches:
            representative = matches[0]
            cards[representative['id']] = {
                **representative, 'series_id': group[0],
                'series_count': len(matches), 'series_size': len(group),
            }

    ordered = [cards[asset_id] for asset_id in photos if asset_id in cards]
    return {**photo_page(ordered, q), 'total': len(photos), 'card_total': len(ordered)}


def gallery_series(db, q, asset_id):
    groups = series_groups(db, series_rules(q))
    group = next((members for members in groups if asset_id in members), [])
    matches = {photo['id']: photo for photo in matching_photos(db, q)} if group else {}
    items = [matches[member] for member in group if member in matches]
    return {**photo_page(items, q), 'total': len(items), 'series_size': len(group)}


def gallery_findspots(db, index_path, q, spot_key=None):
    radius = findspots.findspot_radius(arg(q, 'radius', str(findspots.DEFAULT_RADIUS)))
    spots, links, has_gps = findspots.findspot_catalog(db, index_path, radius)
    if spot_key is not None:
        spot = spots.get(spot_key)
        if spot is None:
            raise FileNotFoundError('Fundstelle nicht gefunden. Bitte die Liste aktualisieren.')
        return {**photo_page(findspots.findspot_photos(spot), q), 'spot': spot.summary()}

    items = [spot.summary() for spot in spots.values()]
    items.sort(key=lambda spot: (spot['name'] is None, -spot['visit_days'], -spot['total'], spot['key']))
    result = {'items': items, 'has_gps': has_gps}
    if asset := arg(q, 'asset'):
        asset_id = int(asset)
        result['manual'] = links.get(findspots.active_sha(db, asset_id))
        result['gps'] = next((spot.key for spot in spots.values()
                              if any(photo['id'] == asset_id for photo in spot.gps)), None)
    return result


def gallery_tours(db, index_path, q, key=None):
    catalog = tours.tour_catalog(db, index_path, tours.tour_rules(q))
    if key is not None:
        tour = catalog.get(key)
        if tour is None:
            raise FileNotFoundError('Tourabschnitt nicht gefunden. Bitte die Liste aktualisieren.')
        fields = ('id', 'capture_date', 'relative_path', 'extension')
        items = [{field: photo[field] for field in fields} for photo in tour.photos]
        return {**photo_page(items, q), 'tour': tour.summary(), 'total': len(items)}

    summaries = [tour.summary() for tour in catalog.values()]
    summaries.sort(key=lambda t: (t['kind'] == 'saved', t['first_day'] or '', t['start'] or ''), reverse=True)
    if arg(q, 'fragments') != '1':
        summaries = [tour for tour in summaries if tour['kind'] != 'fragment']
    result = {'items': summaries}
    if asset := arg(q, 'asset'):
        asset_id = int(asset)
        found = next((tour for tour in catalog.values() if any(photo['id'] == asset_id for photo in tour.photos)), None)
        result['manual'] = found.key if found and found.kind == 'saved' else None
        result['proposal'] = found.key if found and found.kind != 'saved' else None
    return result


def gallery_chronology(db, index_path, q, key=None):
    period = arg(q, 'period', 'day')
    lengths = {'year': 4, 'month': 7, 'day': 10}
    if period not in (*lengths, 'tour'):
        raise ValueError('Unbekannter Zeitraum.')
    reverse = arg(q, 'order') != 'date_asc'
    matching = matching_photos(db, {**q, 'order': ['date_desc']})
    tour_labels = {}
    membership = {}
    if period == 'tour':
        catalog = tours.tour_catalog(db, index_path, tours.tour_rules(q))
        for tour in catalog.values():
            if tour.kind != 'fragment':
                membership.update((photo['id'], tour.key) for photo in tour.photos)
                summary = tour.summary()
                label = tour.name or f"Tourvorschlag · {summary['first_day']} {summary['start_clock']}"
                tour_labels[tour.key] = label
    buckets = {}
    for photo in matching:
        stamp, _, day, clock = tours.photo_clock(photo)
        if period == 'tour':
            group_key = membership.get(photo['id'], 'unknown')
        else:
            group_key = day[:lengths[period]] if day else 'unknown'
        sort_key = (day or '', clock or '', stamp.isoformat() if stamp else '', photo['id'])
        buckets.setdefault(group_key, []).append((photo, sort_key))
    if key is not None:
        dated = sorted(buckets.get(key, []), key=lambda item: item[1], reverse=reverse)
        return {**photo_page([item[0] for item in dated], q), 'total': len(dated)}

    cards = []
    for group_key, dated in buckets.items():
        if group_key == 'unknown':
            label = 'Ohne Tour' if period == 'tour' else 'Ohne Aufnahmedatum'
        else:
            label = tour_labels.get(group_key, group_key)
        cover = max(dated, key=lambda item: item[1])[0]
        cards.append({**cover, 'chrono_key': group_key, 'chrono_label': label, 'chrono_count': len(dated)})
    known = [photo for photo in cards if photo['chrono_key'] != 'unknown']
    unknown = [photo for photo in cards if photo['chrono_key'] == 'unknown']
    if period == 'tour':
        known.sort(key=lambda photo: tours.photo_clock(photo)[2] or '', reverse=reverse)
    else:
        known.sort(key=lambda photo: photo['chrono_key'], reverse=reverse)
    cards = known + unknown
    return {**photo_page(cards, q), 'card_total': len(cards), 'total': len(matching)}


def gallery_map(db, index_path, q):
    photos = findspots.photo_index(db, index_path)
    radius = findspots.findspot_radius(arg(q, 'radius', str(findspots.DEFAULT_RADIUS)))
    spots, _, _ = findspots.findspot_catalog(db, index_path, radius, photos)
    catalog = tours.tour_catalog(db, index_path, tours.tour_rules(q), photos)
    return {
        'photos': [[photo['id'], photo['lat'], photo['lon']] for photo in photos if photo['lat'] is not None],
        'findspots': [{**spot.summary(), 'lat': spot.lat, 'lon': spot.lon} for spot in spots.values()],
        'tours': [{**tour.summary(), 'track': [[p['lat'], p['lon']] for p in tour.photos if p['lat'] is not None]}
                  for tour in catalog.values() if tour.kind != 'fragment'],
    }


def build_group_snapshot(db, index_path, q):
    start = time.perf_counter()
    series_config, tour_config = series_rules(q), tours.tour_rules(q)
    photos = findspots.photo_index(db, index_path)
    hashes = {photo['id']: photo['sha256'] for photo in photos}
    series = {'series-' + hashes[ids[0]]: [hashes[aid] for aid in ids]
              for ids in series_groups(db, series_config)}
    catalog = tours.tour_catalog(db, index_path, tour_config, photos)
    proposals = {key: [photo['sha256'] for photo in tour.photos]
                 for key, tour in catalog.items() if tour.kind == 'proposal'}
    elapsed_ms = round((time.perf_counter() - start) * 1000)
    key = groups.save_run(db, index_path, tours.VERSION, {'series': series_config, 'tours': tour_config},
                          elapsed_ms, series, proposals)
    return {'id': key, 'series': len(series), 'tours': len(proposals), 'elapsed_ms': elapsed_ms}

def folders(db,q):
    root=int(arg(q,'root')); parent=arg(q,'parent').strip('/')
    prefix=parent+'/' if parent else ''
    result={}
    for r in db.execute("SELECT parent_path,count(*) n FROM files WHERE root_id=? AND kind='image' AND state='present' GROUP BY parent_path",(root,)):
        path=r['parent_path']
        if path=='.' or not path.startswith(prefix) or path==parent: continue
        rest=path[len(prefix):]; head,_,tail=rest.partition('/')
        if not head: continue
        item=result.setdefault(head,{'name':head,'path':prefix+head,'count':0,'children':False})
        item['count']+=r['n']; item['children'] |= bool(tail)
    return sorted(result.values(),key=lambda x:x['name'].casefold())

def tags(db,q):
    term=arg(q,'q').strip()
    # Group flat and hierarchical separately; omit the generic st root only from suggestions.
    pattern='%'+term.replace('!','!!').replace('%','!%').replace('_','!_')+'%'
    if arg(q,'scope')=='search':
        cte,p,where=selection(q)
        cte+=', matched AS (SELECT a.id FROM scope s JOIN assets a ON a.content_id=s.content_id JOIN files f ON f.id=s.file_id WHERE '+where+')'
        return asdicts(db.execute(cte+""" SELECT t.name,t.kind,count(DISTINCT at.asset_id) count
          FROM matched m JOIN asset_tags at ON at.asset_id=m.id JOIN tags t ON t.id=at.tag_id
          WHERE t.name LIKE ? ESCAPE '!' AND t.name!='st' GROUP BY t.id ORDER BY count DESC,t.name LIMIT 100""",p+[pattern]))
    return asdicts(db.execute("""SELECT t.name,t.kind,count(DISTINCT at.asset_id) count
        FROM tags t JOIN asset_tags at ON at.tag_id=t.id
        WHERE t.name LIKE ? ESCAPE '!' AND t.name!='st'
        GROUP BY t.id ORDER BY count DESC,t.name LIMIT 100""",(pattern,)))

def detail(db,aid):
    row=db.execute('SELECT a.*,c.sha256,c.size,c.metadata_json,c.metadata_error FROM assets a JOIN contents c ON c.id=a.content_id WHERE a.id=?',(aid,)).fetchone()
    if not row: return None
    d=dict(row); d['metadata']=json.loads(d.pop('metadata_json'))
    d['files']=asdicts(db.execute("""SELECT f.id,f.relative_path,f.extension,f.state,f.size,r.label root,r.base_path,r.status root_status
      FROM files f JOIN storage_roots r ON r.id=f.root_id WHERE f.content_id=? AND f.kind='image' ORDER BY f.state='present' DESC,f.relative_path""",(d['content_id'],)))
    d['tags']=asdicts(db.execute("""SELECT t.name,t.kind FROM asset_tags at JOIN tags t ON t.id=at.tag_id WHERE at.asset_id=? ORDER BY t.kind,t.name""",(aid,)))
    d['sidecars']=asdicts(db.execute("""SELECT DISTINCT x.relative_path,r.label root,s.method,c.metadata_error FROM files f JOIN sidecars s ON s.image_file_id=f.id JOIN files x ON x.id=s.sidecar_file_id JOIN storage_roots r ON r.id=x.root_id JOIN contents c ON c.id=x.content_id WHERE f.content_id=? AND f.state='present' AND x.state='present'""",(d['content_id'],)))
    return d

def source(db,aid):
    for r in db.execute("""SELECT f.*,r.base_path,c.sha256 FROM assets a JOIN files f ON f.content_id=a.content_id JOIN storage_roots r ON r.id=f.root_id JOIN contents c ON c.id=f.content_id WHERE a.id=? AND f.kind='image' AND f.state='present' ORDER BY f.id""",(aid,)):
        try:
            root=Path(r['base_path']).resolve(strict=True)
            rel=PurePosixPath(r['relative_path'])
            if rel.is_absolute() or '..' in rel.parts: continue
            path=(root/Path(*rel.parts)).resolve(strict=True)
            if not path.is_relative_to(root) or not path.is_file(): continue
            st=path.stat()
            if st.st_size!=r['size'] or st.st_mtime_ns!=r['mtime_ns']: continue
            return path
        except (OSError,ValueError): continue
    raise FileNotFoundError('Original fehlt oder wurde verändert. Bitte neu scannen.')


def photo_locations(db, index_path, asset_id):
    sha = findspots.active_sha(db, asset_id)
    position = findspots.indexed_positions(index_path, sha).get(sha)
    lat, lon = (position[0], position[1]) if position else (None, None)
    if position is None:
        try:
            with Image.open(source(db, asset_id)) as image:
                lat, lon = image_gps(image)
        except (OSError, Image.DecompressionBombError):
            pass
    capture = {'lat': lat, 'lon': lon} if lat is not None else None
    return {'capture': capture, 'findspot': findspots.assigned_findspot(index_path, sha)}


def render(db,cache,aid,kind):
    row=db.execute('SELECT c.sha256 FROM assets a JOIN contents c ON a.content_id=c.id WHERE a.id=?',(aid,)).fetchone()
    if not row: raise FileNotFoundError('Unbekanntes Bild')
    sha=row['sha256']
    if len(sha)!=64 or any(c not in '0123456789abcdef' for c in sha): raise ValueError('Ungültiger Hash')
    size=SIZES.get(kind)
    quality={'thumb': 84, 'preview': 91, 'full': 95}[kind]
    target=cache/'v1'/kind/sha[:2]/(sha+'.jpg')
    if target.is_file(): return target
    with RENDER_SLOTS:
        if target.is_file(): return target
        path=source(db,aid)
        target.parent.mkdir(parents=True,exist_ok=True)
        tmp=None
        try:
            with Image.open(path) as im:
                if size is not None: im.draft('RGB',(size,size))
                im=ImageOps.exif_transpose(im)
                if size is not None: im.thumbnail((size,size),Image.Resampling.LANCZOS)
                if 'A' in im.getbands() or 'transparency' in im.info:
                    rgba=im.convert('RGBA'); bg=Image.new('RGB',rgba.size,(30,33,38)); bg.paste(rgba,mask=rgba.getchannel('A')); im=bg
                else: im=im.convert('RGB')
                with NamedTemporaryFile(dir=target.parent,suffix='.tmp',delete=False) as f:
                    tmp=Path(f.name); im.save(f,format='JPEG',quality=quality)
                os.replace(tmp,target)
        finally:
            if tmp and tmp.exists(): tmp.unlink()
    return target

class Handler(BaseHTTPRequestHandler):
    def send_data(self,data,mime,status=200,cache='no-store'):
        self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control',cache); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('Content-Security-Policy',CONTENT_SECURITY_POLICY); self.end_headers(); self.wfile.write(data)
    def json(self,data,status=200): self.send_data(json.dumps(data,ensure_ascii=False).encode(),'application/json; charset=utf-8',status)
    def do_GET(self):
        try:
            host=self.headers.get('Host','').split(':')[0].lower()
            if host not in self.server.allowed_hosts: self.json({'error':'Nur lokaler Zugriff'},403); return
            url=urlsplit(self.path); q=parse_qs(url.query); path=url.path
            if path in STATIC:
                f,mime=STATIC[path]; self.send_data((WEB/f).read_bytes(),mime+'; charset=utf-8'); return
            with closing(database(self.server.db_path)) as db:
                if path=='/api/roots':
                    self.json(asdicts(db.execute("""SELECT r.id,r.label,r.status,r.base_path,(SELECT count(*) FROM files f WHERE f.root_id=r.id AND f.kind='image' AND f.state='present') count FROM storage_roots r ORDER BY r.label"""))); return
                if path=='/api/folders': self.json(folders(db,q)); return
                if path=='/api/tags': self.json(tags(db,q)); return
                if path=='/api/gallery':
                    view = arg(q, 'view')
                    if view == 'chronology':
                        results = gallery_chronology(db, self.server.db_path, q)
                    elif view == 'series':
                        results = grouped_gallery(db, q)
                    else:
                        results = gallery(db, q)
                    self.json(results)
                    return
                if path=='/api/map-overview':
                    self.json(gallery_map(db,self.server.db_path,q))
                    return
                if path=='/api/group-analysis':
                    self.json({'latest': groups.latest_run(self.server.db_path)})
                    return
                parts=path.strip('/').split('/')
                if parts[:2]==['api','tours'] and len(parts) in (2,3):
                    self.json(gallery_tours(db,self.server.db_path,q,parts[2] if len(parts)==3 else None))
                    return
                if len(parts)==3 and parts[:2]==['api','chronology']:
                    self.json(gallery_chronology(db,self.server.db_path,q,parts[2]))
                    return
                if parts[:2]==['api','findspots'] and len(parts) in (2,3):
                    key=parts[2] if len(parts)==3 else None
                    self.json(gallery_findspots(db,self.server.db_path,q,key))
                    return
                if len(parts)==3 and parts[:2]==['api','series']:
                    self.json(gallery_series(db, q, int(parts[2])))
                    return
                if len(parts)==3 and parts[:2]==['api','photo-location']:
                    self.json(photo_locations(db,self.server.db_path,int(parts[2])))
                    return
                if len(parts)==3 and parts[0]=='api' and parts[1] in ('detail','thumb','preview','full','related'):
                    kind=parts[1]; aid=int(parts[2])
                    if kind=='related':
                        from .features import related
                        mode=arg(q,'mode','visual')
                        if mode not in ('visual','place','time'): raise ValueError('Unbekannter Modus')
                        threshold=max(0,min(64,int(arg(q,'threshold','8'))))
                        radius=max(1,min(1000,int(arg(q,'radius','30'))))
                        minutes=max(1,min(1440,int(arg(q,'minutes','5'))))
                        self.json(related(db,self.server.db_path,aid,mode,threshold,radius,minutes))
                        return
                    if kind=='detail':
                        item=detail(db,aid); self.json(item or {'error':'Bild nicht gefunden'},200 if item else 404); return
                    f=render(db,self.server.cache,aid,kind)
                    self.send_data(f.read_bytes(),'image/jpeg',cache='private, max-age=3600'); return
            self.json({'error':'Nicht gefunden'},404)
        except ConnectionError: pass
        except FileNotFoundError as e: self.json({'error':str(e)},404)
        except (ValueError,TypeError) as e: self.json({'error':str(e)},400)
        except (OSError,sqlite3.Error,Image.DecompressionBombError) as e: self.json({'error':str(e)},422)
        except Exception as e:
            self.log_error('%s',e); self.json({'error':'Interner Fehler'},500)

    def do_POST(self):
        try:
            host = self.headers.get('Host', '').lower()
            if host.split(':')[0] not in self.server.allowed_hosts or self.headers.get('Origin', '').lower() != f'http://{host}':
                self.json({'error': 'Schreibzugriff nur aus der Galerie.'}, 403)
                return
            parts = urlsplit(self.path).path.strip('/').split('/')
            collection = parts[1] if len(parts) >= 2 and parts[0] == 'api' else None
            assignment = len(parts) == 4 and parts[2] == 'assignment'
            if not ((len(parts) == 2 and collection in ('findspots', 'tours', 'group-analysis'))
                    or (assignment and collection in ('findspots', 'tours'))):
                self.json({'error': 'Nicht gefunden'}, 404)
                return
            size = int(self.headers.get('Content-Length', '0'))
            if self.headers.get_content_type() != 'application/json' or not 1 <= size <= 32768:
                raise ValueError('Bitte eine JSON-Anfrage mit bis zu 32768 Bytes senden.')
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError('Ungültige JSON-Anfrage.')
            with closing(database(self.server.db_path)) as db:
                if collection == 'group-analysis':
                    self.json(build_group_snapshot(db, self.server.db_path, {key: [value] for key, value in body.items()}), 201)
                elif collection == 'tours':
                    if assignment:
                        if 'tour' not in body:
                            raise ValueError('Bitte die Tour oder eine leere Zuordnung angeben.')
                        sha = findspots.active_sha(db, int(parts[3]))
                        tours.assign_tour(db, self.server.db_path, sha, body['tour'])
                        self.json({'tour': body['tour']})
                    else:
                        settings = tours.tour_rules({key: [value] for key, value in body.items()})
                        key = tours.save_tour(db, self.server.db_path, body.get('keys'), body.get('name'), settings)
                        self.json({'key': key}, 201)
                elif not assignment:
                    candidate, name = body.get('candidate'), body.get('name')
                    if not isinstance(candidate, str) or not isinstance(name, str):
                        raise ValueError('Fundstellenvorschlag und Name sind erforderlich.')
                    radius = findspots.findspot_radius(body.get('radius', findspots.DEFAULT_RADIUS))
                    key = findspots.save_findspot(db, self.server.db_path, candidate, name, radius)
                    self.json({'key': key}, 201)
                else:
                    if 'spot' not in body:
                        raise ValueError('Bitte die Fundstelle oder eine leere Zuordnung angeben.')
                    findspots.assign_findspot(db, self.server.db_path, int(parts[3]), body['spot'])
                    self.json({'spot': body['spot']})
        except ConnectionError:
            pass
        except FileNotFoundError as e:
            self.json({'error': str(e)}, 404)
        except (ValueError, TypeError) as e:
            self.json({'error': str(e)}, 400)
        except (OSError, sqlite3.Error) as e:
            self.json({'error': str(e)}, 422)

    def log_message(self,fmt,*args):
        if '/api/thumb/' not in str(args) and '/api/preview/' not in str(args): super().log_message(fmt,*args)

def main():
    p=argparse.ArgumentParser(description='PhotoLab lokale Galerie')
    p.add_argument('--db',default=os.getenv('PHOTOLAB_DB','data/photolab.sqlite'))
    p.add_argument('--port',type=int,default=8765); p.add_argument('--no-browser',action='store_true')
    p.add_argument('--host', default='127.0.0.1')
    p.add_argument('--allow-host', action='append', default=[])
    a=p.parse_args(); db_path=Path(a.db).resolve()
    if not db_path.is_file(): p.error(f'Datenbank nicht gefunden: {db_path}')
    with closing(database(db_path)) as db:
        if db.execute('PRAGMA user_version').fetchone()[0]!=1: p.error('PhotoLab Schema-Version 1 erforderlich')
        roots=[Path(r[0]).resolve() for r in db.execute('SELECT base_path FROM storage_roots')]
    cache=db_path.parent/'gallery-cache'
    if any(cache.resolve().is_relative_to(r) for r in roots): p.error('Cache darf nicht im Fotoarchiv liegen')
    with ThreadingHTTPServer((a.host, a.port), Handler) as server:
        server.allowed_hosts = {
            '127.0.0.1',
            'localhost',
            a.host,
            *a.allow_host
        }
        server.db_path=db_path; server.cache=cache
        url=f'http://127.0.0.1:{server.server_port}/'
        print(f'PhotoLab Galerie: {url}',flush=True)
        if not a.no_browser: threading.Timer(.3,lambda:webbrowser.open(url)).start()
        try: server.serve_forever()
        except KeyboardInterrupt: pass

if __name__=='__main__': main()
