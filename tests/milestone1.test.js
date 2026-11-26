import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { bufferPolygon, clusterSites, distanceKm, project, unproject } from '../app/geography.js';
import { economics, evaluateDemo, OPTIONS } from '../app/evaluation.js';
import { LAYERS, readGridConfig, readScenario } from '../app/scenario.js';

const readJson = async (path) => JSON.parse(await readFile(new URL(path, import.meta.url), 'utf8'));
const scenario = await readJson('../data/scenario.geojson');
const evaluations = await readJson('../data/evaluations.json');
const assumptions = await readJson('../assumptions.json');

test('fixture uses exactly three layers, unique sites and explicit unknown capacity', () => {
  assert.match(scenario.provenance, /synthetic/i);
  const sites = readScenario(scenario);
  assert.deepEqual([...new Set(sites.map((site) => site.properties.layer))], LAYERS.map(([id]) => id));
  assert.equal(sites.find((site) => site.id === 'east').properties.available_load_mw, null);
  assert.throws(() => readScenario({ ...scenario, features: [...sites, sites[0]] }), /Invalid scenario feature/);
});

test('grid buffer uses validated configuration and geodesic distance', () => {
  const { radiusKm } = readGridConfig(assumptions);
  assert.throws(() => readGridConfig({ grid: { buffer_km: 0 } }), /positive/);
  const origin = [0.036, 0.061];
  for (const point of bufferPolygon(origin, radiusKm)) {
    assert.ok(Math.abs(distanceKm(origin, point) - radiusKm) < .000001);
    assert.ok(distanceKm(point, unproject(project(point))) < .000001);
  }
});

test('cluster membership changes with pixel separation', () => {
  const facilities = scenario.features.filter(({ properties }) => properties.layer === 'facilities');
  const miniature = (coordinates) => project(coordinates).map((n) => n * 30);
  assert.equal(clusterSites(facilities, miniature).length, 1);
  assert.equal(clusterSites(facilities, miniature, 0).length, facilities.length);
});

test('each site and candidate point has seven ordered cards', () => {
  for (const { id } of scenario.features) {
    const result = evaluateDemo(id, evaluations);
    assert.equal(result.length, 7);
    assert.deepEqual(result.map((option) => option.id), OPTIONS.map(([option]) => option));
  }
  const states = new Set(evaluateDemo('cedar', evaluations).map(({ status }) => status));
  assert.deepEqual(states, new Set(['eligible', 'ineligible', 'unknown']));
  assert.ok(evaluateDemo('north', evaluations, true).every(({ status }) => status === 'unknown'));
});

test('economic summary preserves losses and handles unknown inputs', () => {
  assert.deepEqual(economics(10000000, 3000000, 1000000), { profit: 2000000, payback: 5 });
  assert.deepEqual(economics(1, 1, 2), { profit: -1, payback: null });
  assert.deepEqual(economics(1, null, 2), { profit: null, payback: null });
});
