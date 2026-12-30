'use strict';
const $=id=>document.getElementById(id);
const state={root:null,folder:'',label:'',tags:[],exclude:[],cursor:null,history:[],next:null,selected:null,request:0,detailRequest:0,tagRequest:0};
const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
const fmt=v=>Number(v).toLocaleString('de-DE');
const bytes=v=>v<1024? v+' B':v<1048576?(v/1024).toFixed(1)+' KB':(v/1048576).toFixed(1)+' MB';
async function api(path,params,options){const q=new URLSearchParams();for(const [k,v] of Object.entries(params||{})){if(Array.isArray(v))v.forEach(x=>q.append(k,x));else if(v!==null&&v!==undefined&&v!=='')q.append(k,v)}const r=await fetch(path+(q.size?'?'+q:''),options);const j=await r.json();if(!r.ok)throw Error(j.error||r.status);return j}
function postJson(path,body){return api(path,null,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})}
function debounce(fn,ms=250){let t;return(...a)=>{clearTimeout(t);t=setTimeout(()=>fn(...a),ms)}}
function button(text,cls,action,title){const b=el('button',cls,text);b.type='button';b.onclick=action;if(title)b.title=title;return b}
function addTag(tag,exclude=false){tag=tag.trim();if(!tag)return;const other=exclude?'tags':'exclude',target=exclude?'exclude':'tags';state[other]=state[other].filter(x=>x.toLowerCase()!==tag.toLowerCase());if(!state[target].some(x=>x.toLowerCase()===tag.toLowerCase()))state[target].push(tag);$('tagInput').value='';reset()}
function chips(){const out=$('chips');out.replaceChildren();for(const k of ['tags','exclude'])for(const tag of state[k])out.append(button((k==='exclude'?'− ':'')+tag+' ×','chip '+(k==='exclude'?'exclude':''),()=>{state[k]=state[k].filter(x=>x!==tag);reset()},'Filter entfernen'))}
function clearDetail(){state.selected=null;state.detailRequest++;$('detail').replaceChildren(el('p','muted','Wähle ein Bild aus, um Tags, Dateien und Metadaten zu sehen.'));for(const n of $('grid').querySelectorAll('.selected'))n.classList.remove('selected');if($('lightbox').open)$('lightbox').close()}
function reset(){state.cursor=null;state.history=[];clearDetail();chips();loadGallery();loadTags()}
function folderSelect(root,path,label){state.root=root;state.folder=path;state.label=label;updateFolderHighlight();reset()}
function updateFolderHighlight(){for(const b of document.querySelectorAll('.folder'))b.classList.toggle('active',b.dataset.root===String(state.root??'')&&b.dataset.path===state.folder)}
async function loadRoots(){let roots=await api('/api/roots');$('roots').replaceChildren();for(const r of roots)$('roots').append(tree(r.id,'',r.label,r.count,true,r.label,r.status));updateFolderHighlight()}
function tree(root,path,name,count,hasChildren,label,status){const wrap=el('div'),line=el('div','tree-line'),children=el('div','branch');let loaded=false;children.hidden=true;
const toggle=button(hasChildren?'▸':'·','toggle',async()=>{if(!hasChildren)return;children.hidden=!children.hidden;toggle.textContent=children.hidden?'▸':'▾';if(!children.hidden&&!loaded){try{const data=await api('/api/folders',{root,parent:path});children.replaceChildren();for(const f of data)children.append(tree(root,f.path,f.name,f.count,f.children,label));loaded=true;updateFolderHighlight()}catch(e){children.replaceChildren(el('p','error',e.message))}}});toggle.disabled=!hasChildren;
const b=button('▱ '+name,'folder',()=>folderSelect(root,path,label),status==='offline'?'Datenträger offline':path||label);b.dataset.root=String(root);b.dataset.path=path;b.append(el('small','',fmt(count)));line.append(toggle,b);wrap.append(line,children);return wrap}
async function loadTags(){const n=++state.tagRequest;try{const items=await api('/api/tags',{q:$('tagFilter').value,scope:$('tagScope').value,root:state.root,folder:state.folder,tag:state.tags,exclude:state.exclude,mode:$('mode').value,name:$('name').value});if(n!==state.tagRequest)return;const list=$('tagList'),suggestions=$('suggestions');list.replaceChildren();suggestions.replaceChildren();for(const t of items){const line=el('div','tree-line'),b=button('','tagrow',()=>addTag(t.name));b.append(el('span','',t.name),el('small','',fmt(t.count)));const minus=button('−','toggle',()=>addTag(t.name,true),'Tag ausschließen');line.append(b,minus);list.append(line);const opt=el('option');opt.value=t.name;suggestions.append(opt)}}catch(e){if(n===state.tagRequest)$('tagList').replaceChildren(el('p','error',e.message))}}
function galleryFilters() {
    return {root:state.root, folder:state.folder, tag:[...state.tags], exclude:[...state.exclude],
        mode:$('mode').value, name:$('name').value};
}

function readSeriesRules() {
    const fields = $('seriesForm').elements;
    return {max_time_gap_seconds:fields.gap.valueAsNumber * 60,
        max_series_duration_seconds:fields.duration.valueAsNumber * 60,
        min_series_size:fields.minimum.valueAsNumber};
}

let seriesRules = readSeriesRules();
function readTourRules() {
    const fields = $('tourRulesForm').elements;
    return {tour_gap_min:fields.gap.valueAsNumber, tour_duration_min:fields.duration.valueAsNumber,
        tour_radius_m:fields.radius.valueAsNumber};
}
let tourRules = readTourRules();

function photoTile(photo, onSelect = () => select(photo.id), showViewer = true) {
    const tile = button('', 'photo', onSelect, photo.relative_path);
    tile.dataset.id = photo.id;
    tile.classList.toggle('selected', photo.id === state.selected);
    const img = el('img');
    img.loading = 'lazy';
    img.decoding = 'async';
    img.alt = '';
    img.src = '/api/thumb/' + photo.id;
    img.onerror = () => tile.classList.add('broken');
    const name = photo.relative_path.split('/').pop();
    tile.append(img, el('span', 'label', name),
        el('small', '', photo.capture_date?.slice(0, 10) || photo.extension.toUpperCase()));
    if (showViewer) tile.ondblclick = () => openLight(photo.id);
    return tile;
}

function groupPhotos(container, path, params, makeTile, onData = () => {}) {
    const tiles = el('div', 'series-photos');
    const status = el('p', 'muted');
    status.setAttribute('role', 'status');
    const more = button('Weitere Bilder', '', () => load());
    let cursor = null;
    container.replaceChildren(tiles, status, more);

    async function load() {
        more.hidden = true;
        status.textContent = 'Lade Aufnahmen…';
        try {
            const data = await api(path, {...params, cursor, limit:120});
            if (tiles.parentNode !== container) return;
            onData(data);
            tiles.append(...data.items.map(makeTile));
            cursor = data.next_cursor;
            status.textContent = data.total ? '' : 'Keine Aufnahmen für diese Auswahl gefunden.';
            more.textContent = 'Weitere Bilder';
            more.hidden = cursor === null;
        } catch (error) {
            status.textContent = 'Aufnahmen konnten nicht geladen werden: ' + error.message;
            more.textContent = 'Erneut versuchen';
            more.hidden = false;
        }
    }
    load();
}

function photoGroupCard(photo, params) {
    const card = el('div', 'series-card');
    const cover = photoTile(photo);
    const panel = el('div', 'series-panel');
    const isSeries = photo.series_id !== undefined;
    const endpoint = isSeries ? '/api/series/' + photo.series_id : '/api/chronology/' + photo.chrono_key;
    panel.id = isSeries ? 'series-' + photo.series_id : 'chrono-' + photo.chrono_key;
    panel.hidden = true;
    const count = isSeries && photo.series_count !== photo.series_size ?
        fmt(photo.series_count) + ' von ' + fmt(photo.series_size) : fmt(photo.series_size ?? photo.chrono_count);
    const label = (isSeries ? 'Serie' : photo.chrono_label) + ' · ' + count + (count === '1' ? ' Bild' : ' Bilder');
    const toggle = button(label + ' anzeigen', '', () => {
        const open = panel.hidden;
        panel.hidden = !open;
        cover.hidden = open;
        card.classList.toggle('expanded', open);
        toggle.setAttribute('aria-expanded', String(open));
        toggle.textContent = label + (open ? ' einklappen' : ' anzeigen');
        if (open && !panel.hasChildNodes()) groupPhotos(panel, endpoint, params, item => photoTile(item));
    });
    toggle.setAttribute('aria-expanded', 'false');
    toggle.setAttribute('aria-controls', panel.id);
    card.append(cover, toggle, panel);
    return card;
}

function openSeries(assetId) {
    $('seriesBox').showModal();
    groupPhotos($('seriesPhotos'), '/api/series/' + assetId, seriesRules, photo => photoTile(photo, () => {
        $('seriesBox').close();
        select(photo.id);
    }, false));
}

async function loadGallery() {
    const request = ++state.request;
    const period = $('chronologyPeriod').value;
    const view = period ? 'chronology' : $('groupSeries').checked ? 'series' : '';
    const sort = $('sort');
    for (const option of sort.options) {
        option.disabled = Boolean(period) && !option.value.startsWith('date_');
    }
    if (sort.selectedOptions[0]?.disabled) sort.value = 'date_desc';
    const filters = galleryFilters();
    const options = {...filters, ...seriesRules, ...tourRules, view, period, order:sort.value};
    $('status').textContent = 'Suche im Index…';
    $('prev').disabled = $('next').disabled = true;
    $('grid').replaceChildren();
    const start = performance.now();
    try {
        const data = await api('/api/gallery', {...options, cursor:state.cursor, limit:120});
        if (request !== state.request) return;
        state.next = data.next_cursor;
        $('total').textContent = fmt(data.total) + (data.total === 1 ? ' Bild' : ' Bilder');
        $('breadcrumb').textContent = state.root === null ? 'Alle Bilder' : state.label + (state.folder ? ' / ' + state.folder : '');
        const count = view ? fmt(data.items.length) + ' von ' + fmt(data.card_total) + ' Kacheln' : fmt(data.items.length) + ' Bilder';
        $('page').textContent = 'Seite ' + (state.history.length + 1) + ' · ' + count;
        $('prev').disabled = !state.history.length;
        $('next').disabled = data.next_cursor === null;
        $('status').textContent = 'Indexabfrage: ' + Math.round(performance.now() - start) + ' ms';
        const cards = data.items.map(photo => photo.series_id || photo.chrono_key ? photoGroupCard(photo, options) : photoTile(photo));
        if (!cards.length) cards.push(el('div', 'empty', 'Keine Bilder für diese Filter gefunden.'));
        $('grid').replaceChildren(...cards);
        document.querySelector('main').scrollTop = 0;
    } catch (error) {
        if (request !== state.request) return;
        $('status').textContent = 'Fehler: ' + error.message;
        $('total').textContent = 'Galerie nicht verfügbar';
        $('prev').disabled = !state.history.length;
    }
}
function block(parent,title){const d=el('div','detail-block');d.append(el('div','heading',title));parent.append(d);return d}
function textRows(parent,pairs){const kv=el('div','kv');for(const [k,v] of pairs){if(v===null||v===undefined||v==='')continue;kv.append(el('div','',k),el('div','',typeof v==='object'?JSON.stringify(v):String(v)))}parent.append(kv)}
async function select(id){state.selected=id;const n=++state.detailRequest;for(const b of $('grid').querySelectorAll('.photo'))b.classList.toggle('selected',Number(b.dataset.id)===id);const selected=visibleTiles().find(tile=>Number(tile.dataset.id)===id);if(selected)selected.scrollIntoView({block:'nearest'});$('detail').replaceChildren(el('p','muted','Lade Bilddetails…'));if($('lightbox').open)updateLight(id);
try{const d=await api('/api/detail/'+id);if(n!==state.detailRequest)return;const out=$('detail');out.replaceChildren();const img=el('img','detail-image');img.alt='Vorschau';img.src='/api/preview/'+id;img.onclick=()=>openLight(id);img.onerror=()=>{img.replaceWith(el('p','error','Vorschau nicht verfügbar (Format, Offline-Datenträger oder Datei geändert).'))};out.append(img,el('div','detail-title',d.files[0]?.relative_path.split('/').pop()||'Bild '+id));const previewActions=el('div','tools');previewActions.append(button('Große Vorschau','',()=>openLight(id)),button('Karte','',()=>openPhotoMap(id)));out.append(previewActions); const rel=block(out,'Erkundung');const actions=el('div','tools');actions.append(button('Verwandte Aufnahmen','',()=>openRelated(id)),button('Bildserie','',()=>openSeries(id)),button('Fundstelle zuordnen','',()=>openFindspots(id)),button('Tour zuordnen','',()=>openTours(null,id)));rel.append(actions);
const flat=block(out,'Schlagwörter');const tags=el('div','detail-tags');for(const t of d.tags.filter(t=>t.kind==='flat'&&t.name!=='st'))tags.append(button(t.name,'',()=>addTag(t.name),'Als Filter hinzufügen'));if(!tags.children.length)tags.append(el('span','muted','Keine flachen Tags'));flat.append(tags);
const hier=block(out,'Hierarchische Tags');const ht=el('div','detail-tags');for(const t of d.tags.filter(t=>t.kind==='hierarchical'))ht.append(button(t.name,'hier',()=>addTag(t.name)));if(!ht.children.length)ht.append(el('span','muted','Keine hierarchischen Tags'));hier.append(ht);
const files=block(out,'Dateien · '+d.files.length);for(const f of d.files){const x=el('div','file',f.relative_path);x.append(el('small','',f.root+' · '+f.state+' · '+bytes(f.size)),el('small','',f.base_path));const full=f.base_path.replace(/[\\/]$/,'')+(f.base_path.includes('\\')?'\\':'/')+f.relative_path.replace(/\//g,f.base_path.includes('\\')?'\\':'/');x.append(button('Pfad kopieren','',async()=>{try{await navigator.clipboard.writeText(full)}catch{window.prompt('Dateipfad',full)}}));files.append(x)}
const side=block(out,'XMP-Sidecars · '+d.sidecars.length);for(const f of d.sidecars){const x=el('div','file',f.relative_path);x.append(el('small','',f.root+' · '+f.method));if(f.metadata_error)x.append(el('small','error',f.metadata_error));side.append(x)}if(!d.sidecars.length)side.append(el('p','muted','Keine verknüpften Sidecars'));
const meta=block(out,'Metadaten');textRows(meta,[['Asset-ID',d.id],['Aufnahme',d.capture_date],['Auflösung',d.width&&d.height?d.width+' × '+d.height:null],['Dateigröße',bytes(d.size)],...Object.entries(d.metadata).filter(([k,v])=>typeof v!=='object'&&!['width','height'].includes(k))]);if(d.metadata_error)meta.append(el('p','error',d.metadata_error));const raw=el('details');raw.append(el('summary','','Alle Metadaten / SHA-256'),el('pre','',JSON.stringify({sha256:d.sha256,...d.metadata},null,2)));meta.append(raw);
}catch(e){if(n===state.detailRequest)$('detail').replaceChildren(el('p','error',e.message))}}
function visibleTiles(){return [...$('grid').querySelectorAll('.photo')].filter(tile=>!tile.closest('[hidden]'))}
function move(step){const tiles=visibleTiles();const i=tiles.findIndex(tile=>Number(tile.dataset.id)===state.selected);const tile=tiles[i<0?0:i+step];if(tile)select(Number(tile.dataset.id))}
function updateLight(id){const tile=visibleTiles().find(tile=>Number(tile.dataset.id)===id);$('lightTitle').textContent=tile?.title||'Bild '+id;view.id=id;view.full=false;resetZoom();$('fullRes').textContent='Volle Auflösung';$('lightImg').src='/api/preview/'+id}
function openLight(id){if(state.selected!==id)select(id);updateLight(id);if(!$('lightbox').open)$('lightbox').showModal()}
$('search').onsubmit=e=>{e.preventDefault();const raw=$('tagInput').value;const parts=raw.split(',').map(x=>x.trim()).filter(Boolean);for(const t of parts){if(!state.tags.includes(t))state.tags.push(t);state.exclude=state.exclude.filter(x=>x!==t)}$('tagInput').value='';reset()};
$('all').dataset.root='';$('all').dataset.path='';$('all').onclick=()=>folderSelect(null,'','');
$('tagFilter').oninput=debounce(loadTags);$('tagScope').onchange=loadTags;$('tagInput').oninput=debounce(async()=>{try{const t=await api('/api/tags',{q:$('tagInput').value});$('suggestions').replaceChildren(...t.map(x=>{const o=el('option');o.value=x.name;return o}))}catch{}});
$('clear').onclick=()=>{state.tags=[];state.exclude=[];$('name').value='';$('mode').value='and';reset()};$('mode').onchange=reset;$('sort').onchange=reset;$('name').oninput=debounce(reset);$('size').oninput=()=>document.documentElement.style.setProperty('--tile',$('size').value+'px');
$('next').onclick=()=>{if(state.next===null)return;state.history.push(state.cursor);state.cursor=state.next;clearDetail();loadGallery()};$('prev').onclick=()=>{if(!state.history.length)return;state.cursor=state.history.pop();clearDetail();loadGallery()};$('closeDetails').onclick=clearDetail;$('refresh').onclick=()=>{loadRoots().catch(e=>{$('status').textContent=e.message});loadTags();reset()};
$('lightClose').onclick=()=>$('lightbox').close();$('lightPrev').onclick=()=>move(-1);$('lightNext').onclick=()=>move(1);$('lightImg').onerror=()=>{$('lightTitle').textContent='Vorschau nicht verfügbar'};
$('groupSeries').onchange=()=>{if($('groupSeries').checked)$('chronologyPeriod').value='';reset()};
$('chronologyPeriod').onchange=()=>{if($('chronologyPeriod').value)$('groupSeries').checked=false;reset()};
$('seriesForm').onsubmit=event=>{event.preventDefault();seriesRules=readSeriesRules();$('chronologyPeriod').value='';$('groupSeries').checked=true;reset()};
$('copySeries').onclick=async ()=>{
    if (!$('seriesForm').reportValidity()) return;
    const config=JSON.stringify(readSeriesRules(),null,2);
    try { await navigator.clipboard.writeText(config); $('status').textContent='Serienkonfiguration kopiert.'; }
    catch { window.prompt('Serienkonfiguration',config); }
};
$('seriesClose').onclick=()=>$('seriesBox').close();
document.addEventListener('keydown',e=>{if($('relatedBox').open||$('seriesBox').open||$('findspotBox').open||$('photoMapBox').open||$('tourBox').open||['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)||e.ctrlKey||e.altKey||e.metaKey)return;if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();move(e.key==='ArrowRight'?1:-1)}else if(e.key==='Enter'&&state.selected && e.target.tagName!=='BUTTON'&&!$('lightbox').open){e.preventDefault();openLight(state.selected)}});
const view={id:null,full:false,z:1,x:0,y:0,drag:null};
function drawZoom(){const im=$('lightImg');im.style.transform='translate('+view.x+'px,'+view.y+'px) scale('+view.z+')';$('zoomFit').textContent=Math.round(view.z*100)+'% · Einpassen'}
function resetZoom(){view.z=1;view.x=0;view.y=0;drawZoom()}
function zoom(f,cx=0,cy=0){const prev=view.z;view.z=Math.min(20,Math.max(1,prev*f));const actual=view.z/prev;view.x=cx-(cx-view.x)*actual;view.y=cy-(cy-view.y)*actual;if(view.z===1){view.x=view.y=0}drawZoom()}
$('zoomIn').onclick=()=>zoom(1.35);$('zoomOut').onclick=()=>zoom(1/1.35);$('zoomFit').onclick=resetZoom;
$('fullRes').onclick=()=>{if(!view.id)return;view.full=!view.full;$('fullRes').textContent=view.full?'Schnelle Vorschau':'Volle Auflösung';$('lightImg').src='/api/'+(view.full?'full':'preview')+'/'+view.id};
const stage=$('lightStage');stage.addEventListener('wheel',e=>{e.preventDefault();const r=stage.getBoundingClientRect();zoom(e.deltaY<0?1.2:1/1.2,e.clientX-r.left-r.width/2,e.clientY-r.top-r.height/2)},{passive:false});
stage.onpointerdown=e=>{if(view.z<=1||e.button!==0)return;view.drag={id:e.pointerId,x:e.clientX-view.x,y:e.clientY-view.y};stage.setPointerCapture(e.pointerId);stage.classList.add('dragging')};
stage.onpointermove=e=>{if(!view.drag||view.drag.id!==e.pointerId)return;view.x=e.clientX-view.drag.x;view.y=e.clientY-view.drag.y;drawZoom()};
function stopDrag(){view.drag=null;stage.classList.remove('dragging')}stage.onpointerup=stopDrag;stage.onpointercancel=stopDrag;stage.onlostpointercapture=stopDrag;
let relatedAnchor=null,relatedReq=0;
function openRelated(id){relatedAnchor=id;$('relatedTitle').textContent='Verwandte Aufnahmen · #'+id;if(!$('relatedBox').open)$('relatedBox').showModal();loadRelated()}
$('relatedClose').onclick=()=>$('relatedBox').close();
$('relatedMode').onchange=()=>{const m=$('relatedMode').value,p=$('relatedParam');p.value=m==='visual'?8:m==='place'?30:5;p.min=m==='visual'?0:1;p.max=m==='visual'?64:m==='place'?1000:1440;$('relatedParamLabel').firstChild.textContent=m==='visual'?'pHash-Distanz ':m==='place'?'Radius (m) ':'Zeitfenster ± Minuten ';loadRelated()};
$('relatedRun').onclick=loadRelated;
function plotPlaces(data,radius){const canvas=$('placePlot'),ctx=canvas.getContext('2d');canvas.hidden=false;ctx.clearRect(0,0,640,250);ctx.fillStyle='#11161a';ctx.fillRect(0,0,640,250);const a=data.anchor,scale=105/radius,cx=320,cy=125;ctx.strokeStyle='#4b6863';ctx.beginPath();ctx.arc(cx,cy,105,0,Math.PI*2);ctx.stroke();ctx.fillStyle='#a1b5b0';ctx.font='13px system-ui';ctx.fillText('N ↑    '+radius+' m · lokal, keine Kartendaten',12,20);ctx.fillStyle='#ffcb70';ctx.beginPath();ctx.arc(cx,cy,5,0,7);ctx.fill();ctx.fillStyle='#77c7af';for(const p of data.items){const x=(p.lon-a.lon)*111320*Math.cos(a.lat*Math.PI/180)*scale,y=(p.lat-a.lat)*111195*scale;ctx.beginPath();ctx.arc(cx+x,cy-y,4,0,7);ctx.fill()}}
async function loadRelated(){const n=++relatedReq,mode=$('relatedMode').value,val=Number($('relatedParam').value);$('relatedStatus').textContent='Suche…';$('relatedGrid').replaceChildren();$('placePlot').hidden=true;try{const data=await api('/api/related/'+relatedAnchor,{mode,threshold:mode==='visual'?val:8,radius:mode==='place'?val:30,minutes:mode==='time'?val:5});if(n!==relatedReq)return;$('relatedStatus').textContent=data.reason||fmt(data.total)+' Treffer · '+data.items.length+' sichtbar';if(mode==='place'&&data.anchor?.lat!=null)plotPlaces(data,Math.max(1,val));for(const x of data.items){const b=button('','photo',()=>{$('relatedBox').close();select(x.id)});const im=el('img');im.loading='lazy';im.src='/api/thumb/'+x.id;im.alt='';b.append(im,el('span','label',x.relative_path.split('/').pop()),el('small','',mode==='visual'?'pHash '+x.phash_distance+' · dHash '+x.dhash_distance:mode==='place'?x.meters.toFixed(1)+' m':Math.round(x.seconds/60)+' min'));$('relatedGrid').append(b)}}catch(e){if(n===relatedReq)$('relatedStatus').textContent=e.message}}
loadRoots().catch(e=>{$('status').textContent=e.message});loadTags();loadGallery();
