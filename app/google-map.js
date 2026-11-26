import { icon } from './icons.js';
import { markerGlyph } from './industrial-heat.js';
import { relativeLongitude } from './states.js';

const keyName = 'bioloop.googleMapsBrowserKey';
const mapId = 'DEMO_MAP_ID';
const demoHost = 'bioloop-atlas.bountifulllama8.chatgpt.site';

export async function localGoogleKey(hostname = location.hostname, request = fetch) {
  const loopback = ['127.0.0.1', 'localhost', '[::1]'].includes(hostname);
  if (!loopback && hostname !== demoHost) return '';
  const path = loopback ? './google-maps.local.json' : './google-maps.demo.json';
  const response = await request(path, { cache: 'no-store' });
  if (response.status === 404) return '';
  if (!response.ok) throw new Error('Could not read the Maps browser configuration.');
  const config = await response.json();
  if (typeof config?.browserKey !== 'string') throw new Error('The Maps config needs a browserKey string.');
  return config.browserKey.trim();
}

export function stateBounds(state) {
  const origin = state.id === '02' ? -150 : state.id === '15' ? -155 : -96;
  let west = Infinity;
  let east = -Infinity;
  let south = Infinity;
  let north = -Infinity;
  for (const [lon, lat] of state.polygons.flat(2)) {
    const local = relativeLongitude(lon, origin);
    west = Math.min(west, local);
    east = Math.max(east, local);
    south = Math.min(south, lat);
    north = Math.max(north, lat);
  }
  const wrap = (lon) => relativeLongitude(lon, 0);
  return { west: wrap(west + origin), east: wrap(east + origin), south, north };
}

export function markerPosition([lng, lat]) {
  return { lat, lng };
}

export function savedGoogleKey(session = sessionStorage, browser = localStorage) {
  return session.getItem(keyName) ?? browser.getItem(keyName) ?? '';
}

export function saveGoogleKey(key, remember = false, session = sessionStorage, browser = localStorage) {
  if (key && !remember) session.setItem(keyName, key);
  else session.removeItem(keyName);
  if (key && remember) browser.setItem(keyName, key);
  else browser.removeItem(keyName);
}

export function loadGoogleMaps(key, onFailure) {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script');
    const cleanup = () => {
      clearTimeout(timer);
      delete window.bioLoopGoogleMapsReady;
    };
    const fail = (message) => {
      cleanup();
      script.remove();
      const error = new Error(message);
      reject(error);
      onFailure(error);
    };
    const timer = setTimeout(() => fail('Google Maps did not load. Check your connection and browser key.'), 20000);
    window.gm_authFailure = () => fail('Google Maps rejected the key. Check API access and website restrictions.');
    window.bioLoopGoogleMapsReady = async () => {
      try {
        const [maps, markers] = await Promise.all([
          window.google.maps.importLibrary('maps'), window.google.maps.importLibrary('marker'),
        ]);
        cleanup();
        resolve({ Map: maps.Map, Polygon: maps.Polygon, AdvancedMarkerElement: markers.AdvancedMarkerElement });
      } catch {
        fail('Google Maps libraries could not load.');
      }
    };
    script.async = true;
    script.src = 'https://maps.googleapis.com/maps/api/js?' + new URLSearchParams({
      key, loading: 'async', v: 'weekly', callback: 'bioLoopGoogleMapsReady',
    });
    script.addEventListener('error', () => fail('Google Maps could not load. Check your internet connection.'), { once: true });
    document.head.append(script);
  });
}

export function createFacilityMap(container, { Map, Polygon, AdvancedMarkerElement }, onSelect) {
  const map = new Map(container, {
    mapId, mapTypeId: 'roadmap', colorScheme: 'DARK', backgroundColor: '#142421',
    streetViewControl: false, fullscreenControl: false, mapTypeControl: false,
    gestureHandling: 'cooperative', clickableIcons: false,
  });
  let markers = [];
  let outlines = [];
  let candidateOutline;

  return {
    show(state, facilities, selected) {
      map.fitBounds(stateBounds(state), 32);
      for (const outline of outlines) outline.setMap(null);
      outlines = state.polygons.map((polygon) => new Polygon({
        map, paths: polygon.map((ring) => ring.map(markerPosition)), clickable: false,
        strokeColor: '#a1dfb7', strokeWeight: 2, strokeOpacity: .82,
        fillColor: '#477359', fillOpacity: .1,
      }));
      // Co-located records retain their actual coordinates. Offset their icons in screen space.
      const occurrences = new globalThis.Map();
      for (const { marker } of markers) marker.map = null;
      markers = facilities.map((facility) => {
        const coordinateKey = facility.coordinates.join(',');
        const offset = occurrences.get(coordinateKey) ?? 0;
        occurrences.set(coordinateKey, offset + 1);
        const marker = new AdvancedMarkerElement({
          map, position: markerPosition(facility.coordinates), title: facility.name, gmpClickable: true,
        });
        const glyph = document.createElement('span');
        glyph.className = `google-facility-pin ${facility.kind ?? ''}`;
        glyph.innerHTML = icon(markerGlyph(facility));
        if (offset) glyph.style.translate = `${(offset % 2 ? 1 : -1) * Math.ceil(offset / 2) * 34}px 0`;
        marker.append(glyph);
        marker.addEventListener('gmp-click', () => onSelect(facility));
        return { marker, glyph, id: facility.id };
      });
      this.select(selected);
    },
    select(site) {
      candidateOutline?.setMap(null);
      candidateOutline = site?.geometry?.type === 'Polygon' ? new Polygon({
        map, paths: site.geometry.coordinates.map((ring) => ring.map(markerPosition)), clickable: false,
        strokeColor: '#edca81', strokeWeight: 2, strokeOpacity: .92,
        fillColor: '#edca81', fillOpacity: .2,
      }) : undefined;
      for (const { marker, glyph, id: markerId } of markers) {
        glyph.classList.toggle('selected', markerId === site?.id);
        marker.zIndex = markerId === site?.id ? 1 : undefined;
      }
    },
  };
}
