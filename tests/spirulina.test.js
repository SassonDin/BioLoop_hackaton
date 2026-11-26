import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { sizePond, waterHeatingMw } from '../app/spirulina.js';

const defaults = { ambientC: 15, deliveredMw: 15, supplyC: 60, targetC: 35, approachC: 5, lossWm2K: 20 };

test('pond model calculates heat-limited area at 35°C', () => {
  assert.deepEqual(sizePond(defaults), { status: 'estimated', areaHa: 3.75, lossWm2: 400 });
  assert.equal(sizePond({ ...defaults, deliveredMw: 5 }).areaHa, 1.25);
  assert.equal(sizePond({ ...defaults, ambientC: 5 }).areaHa, 2.5);
});

test('pond sizing handles missing data and temperature limits', () => {
  assert.equal(sizePond({ ...defaults, supplyC: 39 }).areaHa, 0);
  assert.equal(sizePond({ ...defaults, deliveredMw: 0 }).areaHa, 0);
  assert.equal(sizePond({ ...defaults, ambientC: null }).status, 'unknown');
  assert.equal(sizePond({ ...defaults, ambientC: 35 }).status, 'no-heating-limit');
});

test('water flow converts to heat without treating a below-approach return as usable', () => {
  const settings = { flowM3h: 1000, supplyC: 60, returnC: 40, targetC: 35, approachC: 5 };
  assert.ok(Math.abs(waterHeatingMw(settings) - 23.222222) < .00001);
  assert.equal(waterHeatingMw({ ...settings, returnC: 30 }), waterHeatingMw(settings));
  assert.equal(waterHeatingMw({ ...settings, returnC: 62 }), null);
});

test('atlas has sourced climates, distinct farm and candidate IDs, and the shortlisted facilities', async () => {
  const load = (name) => readFile(new URL('../data/' + name, import.meta.url), 'utf8').then(JSON.parse);
  const [atlas, facilities] = await Promise.all([load('spirulina-atlas.json'), load('us-sites.json')]);
  assert.equal(atlas.locations.filter(({ kind }) => kind === 'spirulina-candidate').length, 22);
  assert.equal(atlas.locations.filter(({ kind }) => kind === 'spirulina-farm').length, 4);
  assert.equal(atlas.shortlistedFacilities.length, 4);
  const all = [...atlas.locations, ...facilities.sites];
  assert.equal(new Set(all.map(({ id }) => id)).size, all.length);
  for (const { id } of all) {
    assert.ok(Number.isFinite(atlas.climate[id].ambientC));
    assert.match(atlas.climate[id].source, /^https:\/\/power\.larc\.nasa\.gov\//);
  }
});
