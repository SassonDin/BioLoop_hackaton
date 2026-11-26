import { distanceKm } from './geography.js';

export function markerGlyph(site) {
  if (!site.kind || site.kind === 'district-data-center') return 'server';
  if (site.kind === 'steel-heat-user') return 'pick';
  if (site.kind === 'biogas-site') return 'flame';
  if (site.kind.startsWith('district-')) return 'buildings';
  return 'spiral';
}

export function nearestHeatSource(site, facilities) {
  let nearest;
  for (const facility of facilities) {
    if (facility.status !== 'operating') continue;
    const km = distanceKm(site.coordinates, facility.coordinates);
    if (!nearest || km < nearest.km) nearest = { facility, km };
  }
  return nearest;
}

const pairingLabels = {
  documented_operating: 'Documented operating connection',
  screening_candidate: 'Screening candidate',
  proposed_data_center: 'Proposed data center site',
  screened_out_direct_piping: 'Screened out for direct piping',
};

export function industrialPanel(site, inventory, facilities, { el, link }) {
  const section = el('section', '', 'opportunities');
  const card = el('article', '', 'card industrial-heat-card');
  const note = (value) => el('p', value, 'source');
  const steel = site.kind === 'steel-heat-user';
  section.append(el('h3', steel ? 'Steel slag mineralization' : 'District heating'), card);
  card.append(note(site.precision), link('Location source', site.source));
  if (steel) {
    card.append(note('2023 EPA reporting site. Current heat connection, reactive slag and usable CO₂ remain unverified.'));
    const nearest = nearestHeatSource(site, facilities);
    if (nearest) {
      card.append(el('h4', 'Nearest mapped operating data center'),
        note(`${nearest.facility.name} · ${nearest.km.toFixed(2)} km straight line`),
        note(`${nearest.facility.precision}. Pipe route and delivered heat unverified.`));
    }
    const scenario = inventory.clevelandScenario;
    if (scenario.site === site.id) {
      const details = el('details');
      details.append(el('summary', 'Illustrative Cleveland pilot'),
        note(`${scenario.averagePreheatMw.toFixed(2)} MWth direct preheat · ${scenario.directTempC.toFixed(2)} °C upper temperature before route losses`),
        note(`${scenario.supplementalMwh.toLocaleString()} MWhth/year supplemental heat`),
        note(`${new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(scenario.netAnnualUsd)}/year after supplemental heat, excluding 45Q`));
      card.append(details);
    }
  } else {
    for (const pair of inventory.pairings) {
      if (pair.heatSource !== site.id && pair.heatUser !== site.id) continue;
      const other = inventory.locations.find(({ id }) => id === (pair.heatSource === site.id ? pair.heatUser : pair.heatSource));
      card.append(el('h4', other.name), note(pairingLabels[pair.status]),
        note(`${pair.straightKm.toFixed(2)} km straight line · ${pair.routeKm.toFixed(2)} km estimated route`));
      if (pair.maxTransferMw != null) {
        card.append(el('strong', `Up to ${pair.maxTransferMw.toFixed(2)} MWth transferable`),
          note('Annual metered delivery undisclosed.'), link('Transfer capacity source', pair.capacitySource));
      } else {
        card.append(note('Heat delivery and interconnection unverified.'), link('Screening source', pair.source));
      }
    }
  }
  return section;
}
