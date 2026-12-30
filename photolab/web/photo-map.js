'use strict';

const photoMapDialog = $('photoMapBox');
const photoMapStatus = $('photoMapStatus');
const photoMapCanvas = $('photoMapCanvas');
const photoMapOnline = $('photoMapOnline');
let photoMap = null;
let photoMapTiles = null;
let photoMapRequest = 0;

function showMapPoint(location, title, color, center) {
    const position = [location.lat, location.lon];
    const marker = L.circleMarker(position, {
        radius: 8, color, weight: 3, fillColor: color, fillOpacity: 0.8,
    }).addTo(photoMap);
    const caption = el('div', '', title);
    marker.bindTooltip(caption);
    $('photoMapLocations').append(button(title, 'map-point-button ' + center, () => {
        photoMap.setView(position, 16);
        marker.openTooltip();
    }));
    return position;
}

async function openPhotoMap(assetId) {
    if (!assetId || photoMapDialog.open) return;
    const request = ++photoMapRequest;
    photoMapOnline.checked = false;
    photoMapCanvas.hidden = true;
    $('photoMapTools').hidden = true;
    $('photoMapLocations').replaceChildren();
    photoMapStatus.textContent = 'Lade Standort…';
    photoMapDialog.showModal();

    try {
        const {capture, findspot} = await api('/api/photo-location/' + assetId);
        if (request !== photoMapRequest || !photoMapDialog.open) return;
        if (!capture && !findspot) {
            photoMapStatus.textContent = 'Für dieses Bild ist weder ein GPS-Aufnahmeort noch eine Fundstelle verfügbar.';
            return;
        }
        photoMapCanvas.hidden = false;
        $('photoMapTools').hidden = false;
        photoMapStatus.textContent = 'Offline-Punktansicht';
        photoMap = L.map(photoMapCanvas, {minZoom: 2, maxZoom: 19});
        photoMap.attributionControl.setPrefix(false);
        L.control.scale({imperial: false}).addTo(photoMap);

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
        requestAnimationFrame(() => photoMap?.invalidateSize({pan:false}));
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
$('photoMapClose').onclick = () => photoMapDialog.close();
photoMapDialog.onclose = () => {
    photoMapRequest++;
    photoMap?.remove();
    photoMap = null;
    photoMapTiles = null;
};
