export const LAYERS = [
  ['facilities', 'Existing facilities', 'server'],
  ['grid', 'Grid capacity', 'bolt'],
  ['water', 'Water availability', 'drop'],
];

export function readGridConfig(config) {
  const radiusKm = config?.grid?.buffer_km;
  if (!Number.isFinite(radiusKm) || radiusKm <= 0) throw new Error('grid.buffer_km must be positive.');
  return { radiusKm };
}

export function readScenario(collection) {
  const seen = new Set();
  const layerIds = new Set(LAYERS.map(([id]) => id));
  if (collection?.type !== 'FeatureCollection' || typeof collection.provenance !== 'string'
      || !Array.isArray(collection.features)) throw new Error('Invalid scenario collection.');
  for (const item of collection.features) {
    const coordinates = item.geometry?.coordinates;
    if (item.type !== 'Feature' || item.geometry?.type !== 'Point'
        || !Array.isArray(coordinates) || coordinates.length !== 2 || !coordinates.every(Number.isFinite)
        || Math.abs(coordinates[0]) > 180 || Math.abs(coordinates[1]) > 90
        || typeof item.id !== 'string' || seen.has(item.id) || !layerIds.has(item.properties?.layer)
        || typeof item.properties.name !== 'string') throw new Error('Invalid scenario feature.');
    seen.add(item.id);
  }
  return collection.features;
}
