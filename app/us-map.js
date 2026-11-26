import { OPTIONS } from './evaluation.js';
import { createFacilityMap, loadGoogleMaps, localGoogleKey, savedGoogleKey, saveGoogleKey } from './google-map.js';
import { spirulinaScreen } from './evidence.js';
import { icon } from './icons.js';
import { pinPositions, statePath, stateProjection, stateRings } from './states.js';
import { distanceKm } from './geography.js';
import { pondPanel } from './spirulina-panel.js';
import { industrialPanel, markerGlyph } from './industrial-heat.js';

const svg = document.querySelector('#us-shapes');
const viewport = document.querySelector('#us-viewport');
const markerBox = document.querySelector('#us-markers');
const picker = document.querySelector('#state-picker');
const biogasLayer = document.querySelector('#biogas-layer');
const showBiogas = document.querySelector('#show-biogas');
const back = document.querySelector('#back');
const hover = document.querySelector('#hovered');
const panel = document.querySelector('#panel');
const googleContainer = document.querySelector('#google-map');
const googleSetup = document.querySelector('#google-setup');
const googleStatus = document.querySelector('#google-status');
const keyInput = document.querySelector('#google-key');
const rememberGoogle = document.querySelector('#remember-google');
const retryGoogle = document.querySelector('#retry-google');
const forgetGoogle = document.querySelector('#forget-google-key');
const svgNamespace = 'http://www.w3.org/2000/svg';

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function link(text, url) {
  const node = el('a', text);
  node.href = url;
  return node;
}

async function json(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`HTTP ${response.status} loading ${path}`);
  return response.json();
}

function opportunities(site, evidence, config, spirulina, chooseSite, heatSource) {
  const area = el('section', '', 'opportunities');
  if (!site.kind) area.append(el('h3', 'Waste heat opportunities'));
  const cards = el('div', '', 'cards');
  const climate = spirulina.climate[site.id];
  for (const [id, name, glyph] of OPTIONS) {
    if (site.kind && id !== 'spirulina') continue;
    const screening = id === 'spirulina'
      ? spirulinaScreen(config.sidestreams.spirulina, climate?.solar ?? evidence?.solar, site.precision,
        climate?.source ?? evidence?.solarSource, evidence?.water?.length)
      : null;
    const active = screening && (screening.solarPass || site.kind === 'spirulina-farm');
    const card = el(active ? 'details' : 'article', '', `card ${active ? 'spirulina-screen' : 'inactive-option'}`);
    if (!active) card.setAttribute('aria-disabled', 'true');
    const summary = el(active ? 'summary' : 'div', '', 'card-summary');
    const marker = el('span', '', 'card-icon');
    marker.innerHTML = icon(glyph);
    const title = el('div', '', 'card-title');
    title.append(el('h4', name));
    if (active) title.append(el('span', site.kind === 'spirulina-farm' ? 'Documented farm' : 'Available to screen', 'status'));
    summary.append(marker, title);
    card.append(summary);
    if (active) {
      card.open = true;
      const checks = el('dl', '', 'checks');
      for (const { label, glyph: checkIcon, value, unit, note, source, muted } of screening.checks) {
        const row = el('div', '', muted ? 'check-tile muted' : 'check-tile');
        const heading = el('dt');
        const symbol = el('span', '', 'check-icon');
        symbol.innerHTML = icon(checkIcon);
        heading.append(symbol, source ? link(label, source) : label);
        const description = el('dd');
        if (value != null) {
          description.append(el('strong', String(value), 'check-value'));
          if (unit) description.append(el('span', unit, 'check-unit'));
        }
        if (note) description.append(el('span', note, 'check-note'));
        row.append(heading, description);
        checks.append(row);
      }
      card.append(checks);
      if (!site.kind) {
        const nearby = spirulina.locations.filter(({ kind }) => kind === 'spirulina-candidate')
          .map((zone) => ({ zone, km: distanceKm(zone.coordinates, site.coordinates) }))
          .filter(({ km }) => km <= config.sidestreams.spirulina.radius_km)
          .sort((a, b) => a.km - b.km);
        if (nearby.length) {
          const zones = el('div', '', 'pond-zones');
          zones.append(el('h4', 'Nearby candidate zones'));
          for (const { zone, km } of nearby) {
            const button = el('button', `${zone.name} · ${km.toFixed(2)} km straight line`);
            button.type = 'button';
            button.addEventListener('click', () => chooseSite(zone, site));
            zones.append(button);
          }
          card.append(zones);
        }
      }
      if (site.kind === 'spirulina-candidate' && heatSource) {
        const distance = distanceKm(heatSource.coordinates, site.coordinates);
        const connection = el('div', '', 'pond-zones');
        connection.append(el('h4', 'Heat connection'),
          el('p', heatSource.name, 'source'),
          el('strong', `${distance.toFixed(2)} km`),
          el('span', ' straight line', 'source'),
          el('p', 'Reference points. Pipe route and heat delivery unverified.', 'source'));
        card.append(connection);
      }
      card.append(pondPanel({
        el, link, site, climate, config: config.sidestreams.spirulina, approachC: config.thermal.approach_c,
      }));
    }
    cards.append(card);
  }
  area.append(cards);
  return area;
}

async function start() {
  const [topology, data, config, spirulina, industrial, biogas, configuredKey] = await Promise.all([
    json('./data/us-states.topojson'), json('./data/us-sites.json'), json('./assumptions.json'),
    json('./data/spirulina-atlas.json'),
    json('./data/industrial-heat-atlas.json'),
    json('./data/biogas-atlas.json'),
    localGoogleKey().catch(() => {
      googleStatus.textContent = 'Outline map. Check google-maps.local.json or enter a browser key below.';
      return '';
    }),
  ]);
  const states = stateRings(topology);
  const byState = new Map(states.map(({ id }) => [id, []]));
  for (const site of data.sites) {
    if (site.status === 'operating') byState.get(site.state)?.push(site);
  }
  for (const site of spirulina.locations) byState.get(site.state)?.push(site);
  for (const site of industrial.locations) byState.get(site.state)?.push(site);
  const biogasByState = Map.groupBy(biogas, ({ state }) => state);
  const heatFacilities = [...data.sites, ...industrial.locations.filter(({ kind }) => kind === 'district-data-center')];
  const industrialIds = new Set(industrial.locations.map(({ id }) => id));
  const lower = states.filter(({ id }) => id !== '02' && id !== '15');
  const originFor = (id) => id === '02' ? -150 : id === '15' ? -155 : -96;
  let googleMap;
  let googleError;
  let googleLoading = false;
  let attemptedKey = '';

  function visibleSites() {
    const sites = byState.get(state.id);
    return showBiogas.checked ? [...sites, ...(biogasByState.get(state.id) ?? [])] : sites;
  }

  function showMap() {
    const enabled = Boolean(state && googleMap && !googleError);
    googleContainer.hidden = !enabled;
    googleSetup.hidden = !state || enabled;
    forgetGoogle.hidden = !state || !savedGoogleKey();
    retryGoogle.hidden = !googleError || !(savedGoogleKey() || configuredKey);
    svg.hidden = enabled;
    markerBox.hidden = enabled;
    if (enabled) googleMap.show(state, visibleSites(), selected);
    else draw();
  }

  function connectGoogle(key) {
    if (!key || googleLoading) return;
    attemptedKey = key;
    googleLoading = true;
    googleError = undefined;
    googleStatus.textContent = 'Loading Google Maps…';
    const reportFailure = (error) => {
      googleError = error;
      googleLoading = false;
      googleStatus.textContent = `Outline map. ${error.message}`;
      showMap();
    };
    loadGoogleMaps(key, reportFailure).then((api) => {
      if (googleError) return;
      googleMap = createFacilityMap(googleContainer, api, chooseSite);
      googleLoading = false;
      showMap();
    }).catch((error) => {
      if (!googleError) reportFailure(error);
    });
  }
  let state;
  let selected;
  let linkedHeatSource;

  function chooseSite(site, heatSource = undefined) {
    if (site.state !== state.id) chooseState(site.state);
    linkedHeatSource = heatSource;
    selected = site;
    if (!googleContainer.hidden) googleMap.select(site);
    else draw();
    drawPanel(true);
  }

  function drawPanel(moveFocus = false) {
    const overview = el('div', '', 'location');
    const heading = el('h2', selected?.name ?? state?.name ?? 'United States', 'us-panel-title');
    heading.tabIndex = -1;
    overview.append(heading);
    const blocks = [overview];
    if (selected) {
      overview.classList.add('selected-location');
      if (selected.kind === 'biogas-site') {
        const card = el('section', '', 'card industrial-heat-card');
        const roles = { waste_generator: 'Waste generator', upgrader_or_offtaker: 'Upgrader or offtake lead', upgrader: 'Upgrader lead' };
        card.append(el('h3', 'Biogas screening lead'),
          el('p', selected.roles.map((role) => roles[role.trim()] ?? role.replaceAll('_', ' ')).join(' · '), 'source'),
          el('p', selected.precision, 'source'),
          el('p', 'Available feedstock, third-party offtake and data center heat delivery are unverified.', 'source'),
          link('EPA source', selected.source));
        blocks.push(card);
      } else if (industrialIds.has(selected.id)) {
        blocks.push(industrialPanel(selected, industrial, heatFacilities, { el, link }));
      } else {
        if (selected.kind) {
          overview.append(el('p', selected.kind === 'spirulina-farm' ? 'Farm benchmark' : 'Candidate zone', 'source'));
          if (selected.source) overview.append(link('Farm source', selected.source));
        }
        let heatSource = linkedHeatSource;
        if (!heatSource && selected.kind === 'spirulina-candidate') {
          const operating = data.sites.filter(({ status }) => status === 'operating');
          heatSource = operating.reduce((closest, facility) => !closest
            || distanceKm(facility.coordinates, selected.coordinates) < distanceKm(closest.coordinates, selected.coordinates)
            ? facility : closest, undefined);
        }
        blocks.push(opportunities(selected, data.evidence[selected.id], config, spirulina, chooseSite, heatSource));
      }
    } else if (state) {
      const sites = byState.get(state.id);
      const facilities = sites.filter((site) => !site.kind || site.kind === 'district-data-center').length;
      const farms = sites.filter((site) => site.kind === 'spirulina-farm').length;
      const zones = sites.filter((site) => site.kind === 'spirulina-candidate').length;
      const industrialSites = sites.length - facilities - farms - zones;
      overview.append(el('p', `${facilities} data centers · ${farms} Spirulina farms · ${zones} pond zones · ${industrialSites} industrial sites`, 'source'));
      if (showBiogas.checked) overview.append(el('p', `${biogasByState.get(state.id)?.length ?? 0} mapped biogas screening leads`, 'source'));
      if (sites.length) overview.append(el('p', 'Select a map icon for details.', 'source'));
      overview.append(el('p', 'Inventory coverage is partial.', 'source'));
    } else {
      overview.append(el('p', 'Select a state to explore data centers and heat reuse sites.', 'source'));
    }
    panel.replaceChildren(...blocks);
    panel.scrollTop = 0;
    if (moveFocus) heading.focus();
  }

  function chooseState(id, moveFocus) {
    state = states.find((entry) => entry.id === id);
    picker.value = state?.id ?? '';
    back.hidden = !state;
    biogasLayer.hidden = !state;
    hover.textContent = '';
    selected = undefined;
    linkedHeatSource = undefined;
    drawPanel(moveFocus);
    showMap();
    if (state && !attemptedKey) connectGoogle(savedGoogleKey() || configuredKey);
  }

  function draw() {
    if (!googleContainer.hidden) return;
    const width = viewport.clientWidth;
    const height = viewport.clientHeight;
    if (!width || !height) return;
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
    svg.replaceChildren();
    markerBox.replaceChildren();
    const padding = Math.min(28, width * .06);
    const main = stateProjection(state ? [state] : lower, [
      padding, padding, width - 2 * padding, height * (state ? 1 : .80) - 2 * padding,
    ], originFor(state?.id));

    for (const item of state ? [state] : states) {
      let project = main;
      if (!state && ['02', '15'].includes(item.id)) {
        const left = item.id === '02' ? padding : width * .27;
        project = stateProjection([item], [left, height * .8, width * .20, height * .15], originFor(item.id));
      }
      const path = document.createElementNS(svgNamespace, 'path');
      path.classList.add('state-shape');
      path.setAttribute('d', statePath(item, project));
      const title = document.createElementNS(svgNamespace, 'title');
      title.textContent = item.name;
      path.append(title);
      if (state) path.classList.add('zoomed');
      else {
        path.setAttribute('role', 'button');
        path.setAttribute('tabindex', '0');
        path.setAttribute('aria-label', item.name);
        path.addEventListener('pointerenter', () => { hover.textContent = item.name; });
        path.addEventListener('pointerleave', () => { hover.textContent = ''; });
        path.addEventListener('focus', () => { hover.textContent = item.name; });
        path.addEventListener('blur', () => { hover.textContent = ''; });
        path.addEventListener('click', () => chooseState(item.id, false));
        path.addEventListener('keydown', (event) => {
          if (!['Enter', ' '].includes(event.key)) return;
          event.preventDefault();
          chooseState(item.id, true);
        });
      }
      svg.append(path);
    }

    if (!state) return;
    if (selected?.geometry?.type === 'Polygon') {
      const zone = document.createElementNS(svgNamespace, 'path');
      zone.setAttribute('d', statePath({ polygons: [selected.geometry.coordinates] }, main));
      zone.classList.add('spirulina-boundary');
      svg.append(zone);
    }
    const pins = pinPositions(visibleSites(), main, width, height);
    for (const { site, anchor, position } of pins) {
      if (anchor[0] !== position[0] || anchor[1] !== position[1]) {
        const leader = document.createElementNS(svgNamespace, 'line');
        for (const [attribute, value] of Object.entries({
          x1: anchor[0], y1: anchor[1], x2: position[0], y2: position[1],
        })) leader.setAttribute(attribute, value);
        leader.classList.add('pin-leader');
        svg.append(leader);
      }
      const button = el('button', '', `pin ${site.kind ?? 'facilities'}`);
      button.type = 'button';
      button.innerHTML = icon(markerGlyph(site));
      button.setAttribute('aria-label', site.name);
      button.setAttribute('aria-pressed', String(site.id === selected?.id));
      button.style.left = `${position[0]}px`;
      button.style.top = `${position[1]}px`;
      button.title = site.name;
      button.addEventListener('click', () => chooseSite(site));
      markerBox.append(button);
    }
  }

  picker.append(...states.map(({ id, name }) => {
    const option = el('option', name);
    option.value = id;
    return option;
  }));
  picker.addEventListener('change', () => chooseState(picker.value, false));
  showBiogas.addEventListener('change', () => {
    if (!state) return;
    if (!showBiogas.checked && selected?.kind === 'biogas-site') selected = undefined;
    showMap();
    drawPanel();
  });
  back.addEventListener('click', () => {
    chooseState('', false);
    picker.focus();
  });
  googleSetup.addEventListener('submit', (event) => {
    event.preventDefault();
    const key = keyInput.value.trim();
    if (!key || googleLoading) return;
    saveGoogleKey(key, rememberGoogle.checked);
    keyInput.value = '';
    if (attemptedKey) {
      reloadState();
    } else {
      forgetGoogle.hidden = false;
      connectGoogle(key);
    }
  });
  function reloadState() {
    const url = new URL(location.href);
    url.searchParams.set('state', state.id);
    if (url.href === location.href) location.reload();
    else location.replace(url);
  }

  retryGoogle.addEventListener('click', reloadState);
  forgetGoogle.addEventListener('click', () => {
    saveGoogleKey('');
    reloadState();
  });
  new ResizeObserver(draw).observe(viewport);
  chooseState(new URLSearchParams(location.search).get('state') ?? '');
}

start().catch((error) => {
  panel.append(el('p', `The U.S. atlas could not load. ${error.message}`, 'location'));
});
