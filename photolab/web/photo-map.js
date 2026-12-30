'use strict';

const photoMapDialog = $('photoMapBox');
const photoMapStatus = $('photoMapStatus');
const photoMapCanvas = $('photoMapCanvas');
const photoMapOnline = $('photoMapOnline');
let photoMap = null;
let photoMapTiles = null;
let photoMapRequest = 0;

function showMapPoint(location, title, color, styleClass) {
    const position = [location.lat, location.lon];
    const marker = L.circleMarker(position, {
        radius: 8, color, weight: 3, fillColor: color, fillOpacity: 0.8,
    }).addTo(photoMap);
    const caption = el('div', '', title);
    marker.bindTooltip(caption);
    $('photoMapLocations').append(button(title, 'map-point-button ' + styleClass, () => {
        photoMap.setView(position, 16);
        marker.openTooltip();
    }));
    return position;
}

function beginMap(title) {
    const request = ++photoMapRequest;
    $('photoMapTitle').textContent = title;
    photoMapOnline.checked = false;
    photoMapCanvas.hidden = true;
    $('photoMapTools').hidden = true;
    $('photoMapLocations').replaceChildren();
    photoMapStatus.textContent = 'Lade Standort…';
    photoMapDialog.showModal();
    return request;
}

function createMap() {
    photoMapCanvas.hidden = false;
    $('photoMapTools').hidden = false;
    photoMapStatus.textContent = 'Offline-Punktansicht';
    photoMap = L.map(photoMapCanvas, {minZoom: 2, maxZoom: 19});
    photoMap.attributionControl.setPrefix(false);
    L.control.scale({imperial: false}).addTo(photoMap);
    requestAnimationFrame(() => photoMap?.invalidateSize({pan:false}));
}

async function openPhotoMap(assetId) {
    if (!assetId || photoMapDialog.open) return;
    const request = beginMap('Karte zum Bild');

    try {
        const {capture, findspot} = await api('/api/photo-location/' + assetId);
        if (request !== photoMapRequest || !photoMapDialog.open) return;
        if (!capture && !findspot) {
            photoMapStatus.textContent = 'Für dieses Bild ist weder ein GPS-Aufnahmeort noch eine Fundstelle verfügbar.';
            return;
        }
        createMap();

        const positions = [];
        if (capture) positions.push(showMapPoint(capture, 'GPS-Aufnahmeort', '#4eb4ff', 'capture-point'));
        if (findspot) {
            const lon = capture ? capture.lon + ((findspot.lon - capture.lon + 540) % 360 - 180) : findspot.lon;
            const location = {...findspot, lon};
            const title = 'Fundstelle · ' + findspot.name;
            L.circle([location.lat, location.lon], {
                radius: findspot.radius, color: '#f5ae46', fillOpacity: 0.1, interactive:false,
            }).addTo(photoMap);
            positions.push(showMapPoint(location, title, '#f5ae46', 'findspot-point'));
        }
        photoMap.setView(positions[0], 16);
        if (positions.length === 2) $('photoMapLocations').append(button('Beide anzeigen', '', () => {
            photoMap.fitBounds(positions, {padding:[36, 36], maxZoom:17});
        }));
    } catch (error) {
        if (request === photoMapRequest && photoMapDialog.open) photoMapStatus.textContent = error.message;
    }
}

function mapOverlay(label, layer, enabled) {
    const control = el('label', 'series-toggle', label);
    const toggle = el('input');
    toggle.type = 'checkbox';
    toggle.checked = enabled;
    toggle.onchange = () => {
        if (toggle.checked) layer.addTo(photoMap);
        else photoMap.removeLayer(layer);
    };
    if (enabled) layer.addTo(photoMap);
    control.prepend(toggle);
    $('photoMapLocations').append(control);
}

function mapPopup(title, stats, actionLabel, action) {
    const popup = el('div', 'map-popup');
    popup.append(el('strong', '', title));
    if (stats) popup.append(el('p', '', stats));
    popup.append(button(actionLabel, '', () => {
        photoMapDialog.close();
        action();
    }));
    return popup;
}

function tourLine(track) {
    const points = [];
    for (const [lat, lon] of track) {
        const previous = points.at(-1);
        const nearest = previous ? previous[1] + ((lon - previous[1] + 540) % 360 + 360) % 360 - 180 : lon;
        if (!previous || previous[0] !== lat || previous[1] !== nearest) points.push([lat, nearest]);
    }
    return points;
}

async function openMapOverview(key = null, kind = 'tour') {
    if (photoMapDialog.open) return;
    const request = beginMap('Kartenübersicht');
    photoMapStatus.textContent = 'Lade Aufnahmeorte, Fundstellen und Touren…';
    try {
        const data = await api('/api/map-overview', {...tourRules, radius:findspotRadius});
        if (request !== photoMapRequest || !photoMapDialog.open) return;
        if (!data.photos.length && !data.findspots.length) {
            photoMapStatus.textContent = 'Keine GPS-Punkte im Merkmalsindex. Für die Übersicht zuerst die Merkmale scannen.';
            return;
        }
        createMap();
        const locations = [];
        const captureLayer = L.layerGroup();
        const photoRenderer = L.canvas({padding:0.1});
        for (const [id, lat, lon] of data.photos) {
            locations.push([lat, lon]);
            const marker = L.circleMarker([lat, lon], {
                renderer:photoRenderer, radius:4, color:'#4eb4ff', weight:1, fillOpacity:0.65,
            });
            marker.on('click', () => marker.bindPopup(mapPopup('GPS-Aufnahmeort', '', 'Bilddetails öffnen', () => select(id))).openPopup());
            marker.addTo(captureLayer);
        }
        const spotLayer = L.layerGroup();
        const tourLayer = L.layerGroup();
        const shown = new Map();
        for (const spot of data.findspots) {
            const point = [spot.lat, spot.lon];
            locations.push(point);
            const circle = L.circleMarker(point, {
                radius:7, color:'#f5ae46', fillOpacity:spot.name ? 0.9 : 0.25, weight:2,
            }).bindPopup(mapPopup(spot.name || 'GPS-Vorschlag', findspotStats(spot), 'Fundstelle öffnen', () => {
                openFindspots(null, spot.key);
            })).addTo(spotLayer);
            shown.set('spot:' + spot.key, {layer:circle, points:[point]});
        }
        for (const tour of data.tours) {
            const points = tourLine(tour.track);
            if (!points.length) continue;
            const style = {color:tour.kind === 'saved' ? '#5fdbac' : '#9aebcb', weight:3, dashArray:'5 6'};
            const line = points.length > 1 ? L.polyline(points, style) : L.circleMarker(points[0], {...style, radius:6});
            line.bindPopup(mapPopup(tourLabel(tour), tourStats(tour), 'Tour öffnen', () => openTours(tour.key)));
            line.addTo(tourLayer);
            shown.set('tour:' + tour.key, {layer:line, points});
        }

        mapOverlay('Aufnahmeorte', captureLayer, !data.findspots.length && !data.tours.some(tour => tour.track.length));
        mapOverlay('Fundstellen', spotLayer, true);
        mapOverlay('Touren', tourLayer, true);
        const fit = points => photoMap.fitBounds(points, {padding:[36, 36], maxZoom:16});
        const selected = shown.get(kind + ':' + key);
        fit(selected ? selected.points : locations);
        if (selected) selected.layer.openPopup(selected.points[0]);
        $('photoMapLocations').append(button('Gesamtansicht', '', () => fit(locations)));
        if (key && !selected) photoMapStatus.textContent = 'Für diese Auswahl sind keine GPS-Punkte verfügbar.';
        else photoMapStatus.textContent = 'Offline-Punktansicht · Tourverläufe verbinden fotografierte Stationen.';
    } catch (error) {
        if (request === photoMapRequest && photoMapDialog.open) photoMapStatus.textContent = error.message;
    }
}

photoMapOnline.onchange = () => {
    if (!photoMap) return;
    if (!photoMapOnline.checked) {
        photoMapTiles?.remove();
        photoMapTiles = null;
        photoMapStatus.textContent = 'Offline-Punktansicht';
        return;
    }
    photoMapStatus.textContent = 'Online-Karte · Der Kachelanbieter erhält den sichtbaren Kartenausschnitt.';
    photoMapTiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        referrerPolicy: 'origin',
        updateWhenIdle: true,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>',
    }).on('tileerror', () => {
        photoMapStatus.textContent = 'Einige Online-Kacheln konnten nicht geladen werden.';
    }).addTo(photoMap);
};

$('lightMap').onclick = () => openPhotoMap(view.id);
$('mapOverviewOpen').onclick = () => openMapOverview();
$('photoMapClose').onclick = () => photoMapDialog.close();
photoMapDialog.onclose = () => {
    photoMapRequest++;
    photoMap?.remove();
    photoMap = null;
    photoMapTiles = null;
};
