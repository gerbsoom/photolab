'use strict';

const tourDialog = $('tourBox');
const tourBody = $('tourBody');
const tourStatus = $('tourStatus');
const tourSelection = new Set();
let tourAsset = null;
let tourRequest = 0;
let includeFragments = false;
let draftTourName = '';
let tourDayFilter = '';

function tourLabel(tour) {
    if (tour.name) return tour.name;
    return (tour.kind === 'proposal' ? 'Tourvorschlag' : 'Kurzer Abschnitt') + ' · ' + tour.first_day;
}

function tourStats(tour) {
    const days = tour.first_day === tour.last_day ? tour.first_day : tour.first_day + ' – ' + tour.last_day;
    let time = '';
    if (tour.first_day === tour.last_day && tour.start_clock) {
        time = tour.start_clock === tour.end_clock ? tour.start_clock : tour.start_clock + '–' + tour.end_clock;
    }
    return [days, time, fmt(tour.total) + (tour.total === 1 ? ' Bild' : ' Bilder')].filter(Boolean).join(' · ');
}

function openTours(key = null, asset = null) {
    tourAsset = asset;
    tourSelection.clear();
    draftTourName = '';
    tourDayFilter = '';
    tourDialog.showModal();
    if (key) showTour(key);
    else showTourList();
}

function tourAssignment(data, request) {
    const form = el('form', 'tools group-form');
    const label = el('label', '', 'Aufnahme einer Tour zuordnen ');
    const choice = el('select');
    const unset = el('option', '', 'Keine gespeicherte Zuordnung');
    unset.value = '';
    choice.append(unset);
    for (const tour of data.items.filter(item => item.kind === 'saved')) {
        const option = el('option', '', tour.name);
        option.value = tour.key;
        choice.append(option);
    }
    choice.value = data.manual || '';
    label.append(choice);
    const submit = el('button', '', 'Tourzuordnung speichern');
    submit.disabled = choice.options.length <= 1;
    form.append(label, submit);
    const key = data.manual || data.proposal;
    if (key) form.append(button(data.manual ? 'Zugeordnete Tour öffnen' : 'Passenden Abschnitt öffnen', '', () => showTour(key)));
    const asset = tourAsset;
    form.onsubmit = async event => {
        event.preventDefault();
        submit.disabled = true;
        try {
            await postJson('/api/tours/assignment/' + asset, {tour:choice.value || null});
            if ($('chronologyPeriod').value === 'tour') reset();
            if (request === tourRequest) showTourList('Tourzuordnung gespeichert.');
        } catch (error) {
            if (request === tourRequest) tourStatus.textContent = error.message;
            submit.disabled = false;
        }
    };
    return form;
}

function tourCard(tour, update) {
    const row = el('div', 'tour-card');
    const tile = button('', 'findspot-card', () => showTour(tour.key));
    if (tour.preview_id) {
        const image = el('img');
        image.alt = '';
        image.loading = 'lazy';
        image.src = '/api/thumb/' + tour.preview_id;
        tile.append(image);
    }
    const text = el('div');
    text.append(el('strong', '', tourLabel(tour)), el('small', '', tourStats(tour)));
    tile.append(text);
    const label = el('label', 'series-toggle tour-pick', 'Auswählen');
    const check = el('input');
    check.type = 'checkbox';
    check.checked = tourSelection.has(tour.key);
    check.setAttribute('aria-label', tourLabel(tour) + ' auswählen');
    check.onchange = () => {
        if (check.checked) tourSelection.add(tour.key);
        else tourSelection.delete(tour.key);
        update(tour, check.checked);
    };
    label.prepend(check);
    row.append(tile, label);
    return row;
}

async function showTourList(message = '') {
    const request = ++tourRequest;
    $('tourTitle').textContent = 'Touren';
    $('tourBack').hidden = true;
    $('tourSettings').hidden = false;
    tourBody.replaceChildren();
    tourStatus.textContent = 'Suche Tourabschnitte…';
    try {
        const data = await api('/api/tours', {...tourRules, fragments:includeFragments ? 1 : 0, asset:tourAsset});
        if (request !== tourRequest) return;
        tourStatus.textContent = message || '';
        if (tourAsset) tourBody.append(tourAssignment(data, request));
        const form = el('form', 'tools group-form tour-save');
        const label = el('label', '', 'Tourname ');
        const name = el('input');
        name.maxLength = 80;
        name.required = true;
        name.value = draftTourName;
        name.oninput = () => { draftTourName = name.value; };
        label.append(name);
        const save = el('button', '', 'Tour speichern');
        const countLabel = el('span', 'muted');
        const updateSelection = (tour, checked) => {
            const count = tourSelection.size;
            save.disabled = count === 0;
            countLabel.textContent = count + (count === 1 ? ' Abschnitt ausgewählt' : ' Abschnitte ausgewählt');
            if (checked && tour.name && !name.value) draftTourName = name.value = tour.name;
        };
        updateSelection(null, false);
        form.append(label, save, countLabel);
        form.onsubmit = async event => {
            event.preventDefault();
            save.disabled = true;
            try {
                const result = await postJson('/api/tours', {...tourRules, name:name.value, keys:[...tourSelection]});
                if ($('chronologyPeriod').value === 'tour') reset();
                if (request !== tourRequest) return;
                tourSelection.clear();
                draftTourName = '';
                showTour(result.key);
            } catch (error) {
                if (request === tourRequest) tourStatus.textContent = error.message;
                save.disabled = false;
            }
        };
        const filters = el('div', 'tools');
        const fragments = el('label', 'series-toggle', 'Kurze Abschnitte einblenden');
        const checkbox = el('input');
        checkbox.type = 'checkbox';
        checkbox.id = 'tourFragments';
        checkbox.checked = includeFragments;
        checkbox.onchange = () => { includeFragments = checkbox.checked; showTourList(); };
        fragments.prepend(checkbox);
        const dateLabel = el('label', '', 'Aufnahmetag ');
        const date = el('input');
        date.type = 'date';
        date.value = tourDayFilter;
        date.onchange = () => { tourDayFilter = date.value; showTourList(); };
        dateLabel.append(date);
        filters.append(fragments, dateLabel);
        if (tourDayFilter) filters.append(button('Datum zurücksetzen', '', () => { tourDayFilter = ''; showTourList(); }));
        tourBody.append(form, filters);

        for (const [kind, title] of [['saved','Gespeicherte Touren'], ['proposal','Tourvorschläge'], ['fragment','Kurze Abschnitte']]) {
            if (kind === 'fragment' && !includeFragments) continue;
            const matching = data.items.filter(item => item.kind === kind &&
                (!tourDayFilter || item.first_day <= tourDayFilter && item.last_day >= tourDayFilter));
            const section = el('section');
            const grid = el('div', 'findspot-grid');
            section.append(el('h2', '', title), grid);
            if (!matching.length) section.append(el('p', 'muted', 'Keine Einträge.'));
            let shown = 0;
            const more = button('Weitere Einträge', '', () => appendCards());
            function appendCards() {
                const page = matching.slice(shown, shown + 48);
                grid.append(...page.map(item => tourCard(item, updateSelection)));
                shown += page.length;
                more.hidden = shown >= matching.length;
            }
            appendCards();
            section.append(more);
            tourBody.append(section);
        }
    } catch (error) {
        if (request === tourRequest) tourStatus.textContent = error.message;
    }
}

function showTour(key) {
    ++tourRequest;
    $('tourBack').hidden = false;
    $('tourSettings').hidden = true;
    $('tourTitle').textContent = 'Tour';
    tourStatus.textContent = '';
    tourDialog.scrollTop = 0;
    const actions = el('div', 'tools group-form');
    const photos = el('div');
    tourBody.replaceChildren(actions, photos);
    groupPhotos(photos, '/api/tours/' + key, tourRules, photo => photoTile(photo, () => {
        tourDialog.close();
        select(photo.id);
    }, false), ({tour}) => {
        $('tourTitle').textContent = tourLabel(tour);
        tourStatus.textContent = tourStats(tour);
        if (!actions.hasChildNodes() && tour.kind !== 'fragment') {
            actions.append(button('In Kartenübersicht öffnen', '', () => {
                tourDialog.close();
                openMapOverview(key);
            }));
        }
    });
}

async function refreshGroupRun() {
    try {
        const {latest} = await api('/api/group-analysis');
        $('groupRunStatus').textContent = latest ?
            'Lauf ' + latest.id + ' · ' + latest.series + ' Serien · ' + latest.tours + ' Tourvorschläge' :
            'Noch kein Analyselauf gespeichert.';
    } catch (error) {
        $('groupRunStatus').textContent = error.message;
    }
}

$('tourOpen').onclick = () => openTours();
$('tourBack').onclick = () => showTourList();
$('tourClose').onclick = () => tourDialog.close();
tourDialog.onclose = () => { tourRequest++; tourBody.replaceChildren(); };
$('tourSettings').ontoggle = () => { if ($('tourSettings').open) refreshGroupRun(); };
$('tourRulesForm').onsubmit = event => {
    event.preventDefault();
    tourRules = readTourRules();
    tourSelection.clear();
    if ($('chronologyPeriod').value === 'tour') reset();
    showTourList();
};
$('saveGroupRun').onclick = async event => {
    const save = event.currentTarget;
    save.disabled = true;
    $('groupRunStatus').textContent = 'Berechne und speichere Gruppen…';
    try {
        await postJson('/api/group-analysis', {...seriesRules, ...tourRules});
        await refreshGroupRun();
    } catch (error) {
        $('groupRunStatus').textContent = error.message;
    } finally {
        save.disabled = false;
    }
};
