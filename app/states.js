export function stateRings(topology) {
  const { scale, translate } = topology.transform;
  const arcs = topology.arcs.map((arc) => {
    let x = 0;
    let y = 0;
    return arc.map(([dx, dy]) => {
      x += dx;
      y += dy;
      return [x * scale[0] + translate[0], y * scale[1] + translate[1]];
    });
  });
  return topology.objects.states.geometries.filter(({ id }) => Number(id) < 60).map((state) => {
    const polygons = state.type === 'Polygon' ? [state.arcs] : state.arcs;
    return {
      id: state.id,
      name: state.properties.name,
      polygons: polygons.map((polygon) => polygon.map((ring) => ring.flatMap((index, order) => {
        const points = index < 0 ? arcs[~index].slice().reverse() : arcs[index];
        return order ? points.slice(1) : points;
      }))),
    };
  }).sort((a, b) => a.name.localeCompare(b.name));
}

export function relativeLongitude(lon, origin) {
  return ((lon - origin + 540) % 360) - 180;
}

export function stateProjection(states, frame, origin) {
  const input = ([lon, lat]) => [relativeLongitude(lon, origin), -lat];
  const points = states.flatMap(({ polygons }) => polygons.flat(2).map(input));
  const bounds = points.reduce(([west, south, east, north], [x, y]) => [
    Math.min(west, x), Math.min(south, y), Math.max(east, x), Math.max(north, y),
  ], [Infinity, Infinity, -Infinity, -Infinity]);
  const [west, south, east, north] = bounds;
  const [left, top, width, height] = frame;
  const latitudeScale = Math.cos((south + north) * Math.PI / 360);
  const scale = Math.min(width / ((east - west) * latitudeScale), height / (north - south));
  return ([lon, lat]) => {
    const [x, y] = input([lon, lat]);
    return [left + width / 2 + (x - (west + east) / 2) * latitudeScale * scale,
      top + height / 2 + (y - (south + north) / 2) * scale];
  };
}

export function statePath(state, project) {
  return state.polygons.flatMap((polygon) => polygon.map((ring) =>
    'M' + ring.map((point) => project(point).map((value) => value.toFixed(2)).join(',')).join('L') + 'Z',
  )).join('');
}

export function containingState(states, [lon, lat]) {
  const inside = (ring) => {
    let hit = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [a, ya] = ring[i];
      const [b, yb] = ring[j];
      const xa = relativeLongitude(a, lon);
      const xb = relativeLongitude(b, lon);
      if (Math.abs(xa - xb) < 180 && (ya > lat) !== (yb > lat)
          && xa + (xb - xa) * (lat - ya) / (yb - ya) > 0) hit = !hit;
    }
    return hit;
  };
  return states.find(({ polygons }) =>
    polygons.some(([outer, ...holes]) => inside(outer) && !holes.some(inside)));
}

export function pinPositions(sites, project, width, height) {
  const results = [];
  const spacing = 44;
  const clamp = (value, extent) => Math.max(20, Math.min(extent - 20, value));
  for (const site of sites) {
    const anchor = project(site.coordinates);
    let position = anchor.map((value, axis) => clamp(value, axis ? height : width));
    const free = ([x, y]) => results.every(({ position: [a, b] }) => Math.hypot(a - x, b - y) >= spacing);
    for (let ring = 1; !free(position) && ring <= Math.ceil(Math.max(width, height) / spacing); ring++) {
      const steps = ring * 8;
      for (let step = 0; step < steps; step++) {
        const angle = 2 * Math.PI * step / steps;
        const candidate = [
          clamp(anchor[0] + spacing * ring * Math.cos(angle), width),
          clamp(anchor[1] + spacing * ring * Math.sin(angle), height),
        ];
        if (!free(candidate)) continue;
        position = candidate;
        break;
      }
    }
    results.push({ site, anchor, position });
  }
  return results;
}
