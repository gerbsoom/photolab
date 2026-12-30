'use strict';

let findspotAsset = null;
let findspotRadius = $('findspotRadiusForm').elements.radius.valueAsNumber;
let findspotRequest = 0;

function openFindspots(asset = null, key = null) {
    findspotAsset = asset;
    $('findspotBox').showModal();
    if (key) showFindspot(key);
    else showFindspotList();
}

function findspotStats(spot) {
    const parts = [fmt(spot.total) + (spot.total === 1 ? ' Bild' : ' Bilder'),
        fmt(spot.visit_days) + (spot.visit_days === 1 ? ' Besuchstag' : ' Besuchstage')];
    if (spot.first_day) parts.push(spot.first_day === spot.last_day ? spot.first_day : spot.first_day + ' – ' + spot.last_day);
    return parts.join(' · ');
}

function assignmentControls(data, spots, request) {
    const form = el('form', 'tools findspot-assignment');
    const label = el('label', '', 'Aufnahme einer Fundstelle zuordnen ');
    const list = el('select');
    const unset = el('option', '', 'Keine manuelle Zuordnung');
    unset.value = '';
    list.append(unset);
    for (const spot of spots.filter(item => item.name)) {
        const option = el('option', '', spot.name);
        option.value = spot.key;
        list.append(option);
    }
    list.value = data.manual || '';
    label.append(list);
    const submit = el('button', '', 'Zuordnung speichern');
    submit.disabled = list.options.length <= 1;
    form.append(label, submit);
    if (data.manual) form.append(button('Zugeordnete Fundstelle öffnen', '', () => showFindspot(data.manual)));
    if (data.gps && data.gps !== data.manual) form.append(button('GPS-Treffer öffnen', '', () => showFindspot(data.gps)));
    const asset = findspotAsset;
    form.onsubmit = async event => {
        event.preventDefault();
        submit.disabled = true;
        try {
            await postJson('/api/findspots/assignment/' + asset, {spot:list.value || null});
            if (request === findspotRequest) showFindspotList('Zuordnung gespeichert.');
        } catch (error) {
            if (request === findspotRequest) $('findspotStatus').textContent = error.message;
            submit.disabled = false;
        }
    };
    return form;
}

function spotTile(spot) {
    const tile = button('', 'findspot-card', () => showFindspot(spot.key));
    if (spot.preview_id) {
        const preview = el('img');
        preview.alt = '';
        preview.loading = 'lazy';
        preview.src = '/api/thumb/' + spot.preview_id;
        tile.append(preview);
    }
    const caption = el('div');
    caption.append(el('strong', '', spot.name || 'GPS-Vorschlag'), el('small', '', findspotStats(spot)));
    tile.append(caption);
    return tile;
}

async function showFindspotList(message = '') {
    const request = ++findspotRequest;
    const body = $('findspotBody');
    $('findspotTitle').textContent = 'Fundstellen';
    $('findspotBack').hidden = true;
    $('findspotRadiusForm').hidden = false;
    $('findspotStatus').textContent = 'Suche nach wiederkehrenden Besuchen…';
    body.replaceChildren();
    try {
        const data = await api('/api/findspots', {radius:findspotRadius, asset:findspotAsset});
        if (request !== findspotRequest) return;
        const saved = data.items.filter(spot => spot.name);
        const proposed = data.items.filter(spot => !spot.name);
        $('findspotStatus').textContent = message || (data.has_gps ? '' :
            'Keine GPS-Daten im Merkmalsindex. Gegebenenfalls photolab.features scan ausführen.');
        if (findspotAsset) body.append(assignmentControls(data, saved, request));
        for (const [heading, spots, empty] of [
            ['Gespeicherte Fundstellen', saved, 'Noch keine Fundstellen gespeichert.'],
            ['GPS-Vorschläge', proposed, 'Bei diesem Radius keine Wiederbesuche gefunden.'],
        ]) {
            const section = el('section');
            section.append(el('h2', '', heading));
            if (!spots.length) section.append(el('p', 'muted', empty));
            const grid = el('div', 'findspot-grid');
            const more = button('Weitere Fundstellen', '', () => addSpots());
            let shown = 0;
            function addSpots() {
                const next = spots.slice(shown, shown + 48);
                grid.append(...next.map(spotTile));
                shown += next.length;
                more.hidden = shown >= spots.length;
            }
            addSpots();
            section.append(grid, more);
            body.append(section);
        }
    } catch (error) {
        if (request === findspotRequest) $('findspotStatus').textContent = error.message;
    }
}

function saveFindspotForm(spot, request) {
    const form = el('form', 'tools findspot-confirm');
    const label = el('label', '', 'Name der Fundstelle ');
    const name = el('input');
    name.required = true;
    name.maxLength = 80;
    label.append(name);
    const submit = el('button', '', 'Fundstelle speichern');
    form.append(label, submit);
    form.onsubmit = async event => {
        event.preventDefault();
        submit.disabled = true;
        try {
            const data = await postJson('/api/findspots', {candidate:spot.key, name:name.value, radius:spot.radius});
            if (request === findspotRequest) showFindspot(data.key);
        } catch (error) {
            if (request === findspotRequest) $('findspotStatus').textContent = error.message;
            submit.disabled = false;
        }
    };
    return form;
}

function showFindspot(key) {
    const request = ++findspotRequest;
    const body = $('findspotBody');
    const grid = el('div', 'series-photos');
    const actions = el('div');
    const more = button('Weitere Bilder', '', () => load());
    let cursor = null;
    $('findspotBox').scrollTop = 0;
    $('findspotTitle').textContent = 'Fundstelle';
    $('findspotRadiusForm').hidden = false;
    $('findspotBack').hidden = false;
    body.replaceChildren(actions, grid, more);

    async function load() {
        more.hidden = true;
        $('findspotStatus').textContent = 'Lade Aufnahmen…';
        try {
            const data = await api('/api/findspots/' + key, {radius:findspotRadius, cursor, limit:120});
            if (request !== findspotRequest) return;
            const spot = data.spot;
            $('findspotTitle').textContent = spot.name || 'GPS-Vorschlag';
            $('findspotStatus').textContent = findspotStats(spot) + ' · Radius ' + spot.radius + ' m';
            if (!actions.hasChildNodes()) {
                if (!spot.name) actions.append(saveFindspotForm(spot, request));
                actions.append(button('In Kartenübersicht öffnen', '', () => {
                    $('findspotBox').close();
                    openMapOverview(spot.key, 'spot');
                }));
            }
            for (const photo of data.items) {
                const tile = photoTile(photo, () => { $('findspotBox').close(); select(photo.id); }, false);
                const label = {gps:'GPS-Aufnahmeort', manual:'Manuell zugeordnet', both:'GPS-Aufnahmeort · manuell zugeordnet'};
                tile.append(el('small', '', label[photo.membership]));
                grid.append(tile);
            }
            cursor = data.next_cursor;
            more.textContent = 'Weitere Bilder';
            more.hidden = cursor === null;
        } catch (error) {
            if (request !== findspotRequest) return;
            $('findspotStatus').textContent = error.message;
            more.textContent = 'Erneut versuchen';
            more.hidden = false;
        }
    }
    load();
}

$('findspotOpen').onclick = () => openFindspots();
$('findspotBack').onclick = () => showFindspotList();
$('findspotClose').onclick = () => $('findspotBox').close();
$('findspotBox').onclose = () => { findspotRequest++; };
$('findspotRadiusForm').onsubmit = event => {
    event.preventDefault();
    findspotRadius = event.currentTarget.elements.radius.valueAsNumber;
    showFindspotList();
};
