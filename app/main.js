import { bufferPolygon, clusterSites, distanceKm, project, unproject } from './geography.js';
import { icon } from './icons.js';
import { LAYERS, readGridConfig, readScenario } from './scenario.js';
import { renderPanel } from './panel.js';

const surface = document.querySelector('#map-surface');
const scene = document.querySelector('#scene');
const markers = document.querySelector('#markers');
const zones = document.querySelector('#zones');
const panel = document.querySelector('#panel');
const layers = document.querySelector('#layers');
const active = new Set(LAYERS.map(([id]) => id));
const center = { x: .5, y: .5 };
let zoom = 1;
let drag;

async function load(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`Could not load ${path} (HTTP ${response.status}).`);
  return response.json();
}

function pointAt([x, y]) {
  return [(x - center.x) * zoom * surface.clientWidth + surface.clientWidth / 2,
    (y - center.y) * zoom * surface.clientHeight + surface.clientHeight / 2];
}

function pin(name, className, position, content, handleClick) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = `pin ${className}`;
  button.setAttribute('aria-label', name);
  button.style.left = `${position[0]}px`;
  button.style.top = `${position[1]}px`;
  button.innerHTML = content;
  button.addEventListener('click', handleClick);
  return button;
}

async function start() {
  const [collection, scenarios, config] = await Promise.all([
    load('./data/scenario.geojson'), load('./data/evaluations.json'), load('./assumptions.json'),
  ]);
  const sites = readScenario(collection);
  const { radiusKm } = readGridConfig(config);
  let selected = { site: sites.find(({ properties }) => properties.layer === 'facilities') ?? sites[0] };

  function draw() {
    const focusKey = markers.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    const [x, y] = pointAt([0, 0]);
    scene.style.transform = `translate(${x}px, ${y}px) scale(${zoom})`;
    const next = [];
    const nextZones = [];
    for (const [layer, , glyph] of LAYERS) {
      if (!active.has(layer)) continue;
      const layerSites = sites.filter(({ properties }) => properties.layer === layer);
      const gridSites = layer === 'grid' ? layerSites : [];
      for (const site of gridSites) {
        const polygon = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
        polygon.setAttribute('points', bufferPolygon(site.geometry.coordinates, radiusKm)
          .map((coordinates) => project(coordinates).map((value) => value * 1000).join(',')).join(' '));
        const capacity = site.properties.available_load_mw;
        polygon.dataset.capacity = capacity == null ? 'unknown' : capacity >= 80 ? 'high' : 'moderate';
        if (selected.site.id === site.id) polygon.classList.add('selected');
        polygon.addEventListener('click', (event) => {
          const rect = surface.getBoundingClientRect();
          const coordinates = unproject([
            center.x + ((event.clientX - rect.left) / rect.width - .5) / zoom,
            center.y + ((event.clientY - rect.top) / rect.height - .5) / zoom,
          ]);
          if (distanceKm(site.geometry.coordinates, coordinates) <= radiusKm) select(site, coordinates);
        });
        nextZones.push(polygon);
      }
      const clusters = clusterSites(layerSites, (coordinates) => pointAt(project(coordinates)), zoom < 2.2 ? 56 : 0);
      for (const { anchor, sites: group } of clusters) {
        if (anchor[0] < 20 || anchor[0] > surface.clientWidth - 20
          || anchor[1] < 20 || anchor[1] > surface.clientHeight - 20) continue;
        const [site] = group;
        if (group.length > 1) {
          const cluster = pin(`${group.length} ${layer} markers. Zoom in to explore.`, `${layer} cluster`, anchor,
            `${icon(glyph)}<span>${group.length}</span>`, () => {
              const [cx, cy] = project(site.geometry.coordinates);
              setCamera(2.2, cx, cy);
              markers.querySelector('button[data-key="' + CSS.escape(site.id) + '"]')?.focus({ preventScroll: true });
            });
          cluster.dataset.key = `cluster-${site.id}`;
          next.push(cluster);
        } else {
          const type = site.properties.type ?? '';
          const button = pin(`${site.properties.name}, ${type || 'grid connection'}`, `${layer} ${type.toLowerCase().split(' ')[0]}`,
            anchor, icon(glyph), (event) => select(site, undefined, event.detail === 0));
          button.dataset.key = site.id;
          button.setAttribute('aria-pressed', String(selected.site.id === site.id && !selected.coordinates));
          const label = document.createElement('span');
          label.className = 'pin-label';
          label.textContent = site.properties.name;
          button.append(label);
          next.push(button);
        }
      }
    }
    if (active.has('grid') && selected.coordinates) {
      const point = document.createElement('span');
      const [left, top] = pointAt(project(selected.coordinates));
      point.className = 'candidate-point';
      point.style.left = `${left}px`;
      point.style.top = `${top}px`;
      next.push(point);
    }
    zones.replaceChildren(...nextZones);
    markers.replaceChildren(...next);
    if (focusKey) next.find((item) => item.dataset.key === focusKey)?.focus({ preventScroll: true });
    document.querySelector('#zoom-in').setAttribute('aria-disabled', String(zoom >= 3.5));
    document.querySelector('#zoom-out').setAttribute('aria-disabled', String(zoom <= 1));
  }

  function select(site, coordinates, focusPanel = false) {
    selected = { site, coordinates };
    renderPanel(panel, selected, scenarios, collection.provenance, radiusKm);
    panel.scrollTop = 0;
    draw();
    if (focusPanel) panel.querySelector('h2').focus();
  }

  function setCamera(scale, x = center.x, y = center.y) {
    zoom = Math.max(1, Math.min(3.5, scale));
    surface.classList.toggle('zoomed', zoom > 1);
    const margin = .5 / zoom;
    center.x = Math.max(margin, Math.min(1 - margin, x));
    center.y = Math.max(margin, Math.min(1 - margin, y));
    draw();
  }

  for (const [id, label, glyph] of LAYERS) {
    const wrapper = document.createElement('label');
    wrapper.className = id;
    const control = document.createElement('input');
    control.type = 'checkbox';
    control.checked = true;
    const visual = document.createElement('span');
    visual.innerHTML = icon(glyph);
    wrapper.append(control, visual, document.createTextNode(label));
    control.addEventListener('change', () => {
      if (control.checked) active.add(id);
      else active.delete(id);
      draw();
    });
    layers.append(wrapper);
  }
  document.querySelector('#zoom-in').addEventListener('click', () => setCamera(zoom * 1.4));
  document.querySelector('#zoom-out').addEventListener('click', () => setCamera(zoom / 1.4));
  document.querySelector('#reset').addEventListener('click', () => setCamera(1, .5, .5));
  surface.tabIndex = 0;
  surface.setAttribute('aria-label', 'Map. Use arrow keys to pan when zoomed in.');
  surface.addEventListener('keydown', (event) => {
    if (event.target !== surface) return;
    const offset = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (!offset) return;
    event.preventDefault();
    setCamera(zoom, center.x + offset[0] * .08 / zoom, center.y + offset[1] * .08 / zoom);
  });

  surface.addEventListener('pointerdown', (event) => {
    if (zoom === 1 || event.button !== 0 || event.target.closest('button')) return;
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY, cx: center.x, cy: center.y, moved: false };
  });
  surface.addEventListener('pointermove', (event) => {
    if (drag?.id !== event.pointerId) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 5) return;
    if (!drag.moved) surface.setPointerCapture(event.pointerId);
    drag.moved = true;
    setCamera(zoom, drag.cx - dx / surface.clientWidth / zoom, drag.cy - dy / surface.clientHeight / zoom);
  });
  for (const event of ['pointerup', 'pointercancel', 'lostpointercapture']) {
    surface.addEventListener(event, () => { drag = undefined; });
  }
  new ResizeObserver(draw).observe(surface);
  select(selected.site);
}

start().catch((error) => {
  const message = document.querySelector('#map-message');
  message.textContent = `The demo could not start. ${error.message}`;
  message.hidden = false;
  panel.setAttribute('aria-busy', 'false');
});
