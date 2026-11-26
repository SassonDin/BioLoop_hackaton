import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { containingState, pinPositions, statePath, stateProjection, stateRings } from '../app/states.js';
import { spirulinaScreen } from '../app/evidence.js';
import { markerPosition, savedGoogleKey, saveGoogleKey, stateBounds } from '../app/google-map.js';
import { markerGlyph, nearestHeatSource } from '../app/industrial-heat.js';

const load = async (file) => JSON.parse(await readFile(new URL('../' + file, import.meta.url), 'utf8'));
const states = stateRings(await load('data/us-states.topojson'));
const snapshot = await load('data/us-sites.json');
const { sidestreams } = await load('assumptions.json');

test('industrial inventory links only the documented connection to verified transfer capacity', async () => {
  const { locations, pairings, clevelandScenario } = await load('data/industrial-heat-atlas.json');
  const byId = new Map(locations.map((site) => [site.id, site]));
  assert.equal(byId.size, locations.length);
  for (const pair of pairings) {
    assert.ok(byId.has(pair.heatSource) && byId.has(pair.heatUser));
    assert.equal(pair.maxTransferMw != null, pair.status === 'documented_operating');
  }
  const steel = locations.filter(({ kind }) => kind === 'steel-heat-user');
  assert.equal(steel.length, 73);
  const mappedCenters = [...snapshot.sites, ...locations.filter(({ kind }) => kind === 'district-data-center')];
  for (const site of steel) {
    assert.equal(site.status, 'historical_reporter');
    assert.ok(Number.isFinite(nearestHeatSource(site, mappedCenters)?.km));
  }
  assert.equal(markerGlyph(byId.get(clevelandScenario.site)), 'pick');
  assert.ok(pairings.every(({ heatUser }) => heatUser !== clevelandScenario.site));
});

test('Google Maps key survives a fresh tab only with browser persistence enabled', () => {
  const storage = () => {
    const items = new Map();
    return {
      getItem: (key) => items.get(key) ?? null,
      setItem: (key, value) => items.set(key, value),
      removeItem: (key) => items.delete(key),
    };
  };
  const browser = storage();
  const tab = storage();
  saveGoogleKey('test-key', false, tab, browser);
  assert.equal(savedGoogleKey(tab, browser), 'test-key');
  assert.equal(savedGoogleKey(storage(), browser), '');
  saveGoogleKey('test-key', true, tab, browser);
  assert.equal(savedGoogleKey(storage(), browser), 'test-key');
  saveGoogleKey('', false, tab, browser);
  assert.equal(savedGoogleKey(storage(), browser), '');
});

test('Google Maps uses stored longitude and latitude in the proper order', () => {
  for (const facility of snapshot.sites) {
    const [lng, lat] = facility.coordinates;
    assert.deepEqual(markerPosition(facility.coordinates), { lat, lng });
  }
});

test('Google Maps bounds fit Nevada and cross the antimeridian for Alaska', () => {
  const nevada = stateBounds(states.find(({ id }) => id === '32'));
  assert.ok(nevada.west < -119 && nevada.east > -115);
  assert.ok(nevada.south < 36 && nevada.north > 41);
  const alaska = stateBounds(states.find(({ id }) => id === '02'));
  assert.ok(alaska.west > alaska.east);
  assert.ok(alaska.south < alaska.north);
});

test('national overview has all 50 states and DC, with usable Alaska and Hawaii insets', () => {
  assert.equal(states.length, 51);
  const alaska = states.find((state) => state.id === '02');
  const hawaii = states.find((state) => state.id === '15');
  assert.equal(containingState(states, [-149.9, 61.22]).id, '02');
  assert.equal(containingState(states, [-157.87, 21.32]).id, '15');
  assert.equal(containingState(states, [-112.07, 33.45]).id, '04');
  for (const [state, meridian] of [[alaska, -150], [hawaii, -155]]) {
    const project = stateProjection([state], [10, 15, 130, 80], meridian);
    const bounds = state.polygons.flat(2).map(project);
    assert.ok(bounds.every(([x, y]) => x >= 9.99 && x <= 140.01 && y >= 14.99 && y <= 95.01));
  }
});

test('state selection fits the outline and plots actual records in their published state', () => {
  assert.ok(snapshot.sites.length > 10);
  for (const site of snapshot.sites) {
    const state = states.find(({ id }) => id === site.state);
    assert.equal(containingState(states, site.coordinates)?.id, state.id, site.name);
    const project = stateProjection([state], [10, 10, 600, 400], -96);
    assert.match(statePath(state, project), /^M[\d.]+,[\d.]+L/);
    assert.match(site.source, /^https:\/\/www\.(datacenters\.google|switch\.com)\//);
    assert.equal(site.status, 'operating');
    assert.equal(site.facilityMw, null);
    const evidence = snapshot.evidence[site.id];
    assert.ok(evidence.solar === null || evidence.solar >= 0);
    assert.ok(evidence.water.every((item) => item.coordinates.every(Number.isFinite)));
    assert.ok(evidence.grid.every((item) => item.coordinates.every(Number.isFinite)));
  }
});

test('Nevada has one selectable icon per facility, even for coincident map points', () => {
  const nevada = snapshot.sites.filter(({ state }) => state === '32');
  assert.deepEqual(new Set(nevada.map(({ operator }) => operator)), new Set(['Google', 'Switch']));
  assert.equal(nevada.length, 4);
  const pins = pinPositions(nevada, () => [145, 50], 150, 160);
  assert.equal(pins.length, nevada.length);
  assert.ok(pins.every(({ position: [x, y] }) => x >= 20 && x <= 130 && y >= 20 && y <= 140));
  assert.equal(new Set(pins.map(({ position }) => position.join(','))).size, nevada.length);
});

test('solar evidence explains the check without granting eligibility from a locality proxy', () => {
  const rule = sidestreams.spirulina;
  const passesSolar = spirulinaScreen(rule, 5.2, 'Census place reference point', undefined, 4);
  assert.equal(passesSolar.status, 'unknown');
  assert.equal(passesSolar.solarPass, true);
  assert.equal(passesSolar.checks[0].note, '✓ 3.50 minimum');
  assert.equal(passesSolar.checks[2].value, 4);
  assert.equal(spirulinaScreen(rule, 3, 'Census place reference point').status, 'unknown');
  assert.equal(spirulinaScreen(rule, 3, 'campus').status, 'ineligible');
  assert.equal(spirulinaScreen(rule, null, 'campus').checks[0].value, null);
});
