export const REGION = { west: -.18, east: .18, south: -.112, north: .112 };
const earthRadiusKm = 6371;
const radians = (degrees) => degrees * Math.PI / 180;

export function distanceKm([lonA, latA], [lonB, latB]) {
  const h = Math.sin(radians(latB - latA) / 2) ** 2
    + Math.cos(radians(latA)) * Math.cos(radians(latB)) * Math.sin(radians(lonB - lonA) / 2) ** 2;
  return 2 * earthRadiusKm * Math.asin(Math.sqrt(Math.min(1, h)));
}

export function project([lon, lat], bounds = REGION) {
  return [(lon - bounds.west) / (bounds.east - bounds.west),
    (bounds.north - lat) / (bounds.north - bounds.south)];
}

export function unproject([x, y], bounds = REGION) {
  return [bounds.west + x * (bounds.east - bounds.west),
    bounds.north - y * (bounds.north - bounds.south)];
}

export function bufferPolygon([lon, lat], radiusKm) {
  const angular = radiusKm / earthRadiusKm;
  const latitude = radians(lat);
  return Array.from({ length: 72 }, (_, index) => {
    const bearing = index * 2 * Math.PI / 72;
    const nextLat = Math.asin(Math.sin(latitude) * Math.cos(angular)
      + Math.cos(latitude) * Math.sin(angular) * Math.cos(bearing));
    const nextLon = radians(lon) + Math.atan2(Math.sin(bearing) * Math.sin(angular) * Math.cos(latitude),
      Math.cos(angular) - Math.sin(latitude) * Math.sin(nextLat));
    return [((nextLon * 180 / Math.PI + 540) % 360) - 180, nextLat * 180 / Math.PI];
  });
}

export function clusterSites(sites, position, threshold = 40) {
  const clusters = [];
  for (const site of sites) {
    const point = position(site.geometry.coordinates);
    const cluster = clusters.find(({ anchor }) => Math.hypot(point[0] - anchor[0], point[1] - anchor[1]) < threshold);
    if (cluster) cluster.sites.push(site);
    else clusters.push({ anchor: point, sites: [site] });
  }
  return clusters;
}
