import { economics, evaluateDemo } from './evaluation.js';
import { icon } from './icons.js';

const decimals = { minimumFractionDigits: 2, maximumFractionDigits: 2 };
const number = new Intl.NumberFormat('en-US', decimals);
const currency = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', ...decimals });
const compact = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', notation: 'compact', ...decimals });
const percent = new Intl.NumberFormat('en-US', { style: 'percent', ...decimals });
const statuses = { eligible: 'Eligible', ineligible: 'Ineligible', unknown: 'Insufficient data' };

function element(tag, className, content) {
  const node = document.createElement(tag);
  node.className = className;
  if (content !== undefined) node.textContent = content;
  return node;
}

function metrics(entries, className) {
  const list = element('dl', className);
  for (const [label, value] of entries) {
    const metric = element('div', '');
    metric.append(element('dt', '', label), element('dd', '', value));
    list.append(metric);
  }
  return list;
}

function buildCard(option) {
  const eligible = option.status === 'eligible';
  const card = element(eligible ? 'details' : 'article', `card ${option.status}`);
  const summary = element(eligible ? 'summary' : 'div', 'card-summary');
  const glyph = element('span', 'card-icon');
  glyph.innerHTML = icon(option.icon);
  const name = element('div', 'card-title');
  name.append(element('h4', '', option.name), element('span', 'status', statuses[option.status]));
  summary.append(glyph, name);
  card.append(summary);

  if (!eligible) {
    card.append(element('p', 'reason', option.reason));
    return card;
  }

  const { capex, revenue, opex, heat, heatFraction, production, productionUnit } = option.metrics;
  const { profit, payback } = economics(capex, revenue, opex);
  const chevron = element('span', 'chevron', '⌄');
  chevron.setAttribute('aria-hidden', 'true');
  summary.append(chevron, metrics([
    ['CAPEX', compact.format(capex)],
    ['Payback', payback === null ? 'No payback' : `${number.format(payback)} yr`],
    ['Heat used', `${number.format(heat)} MWth`],
  ], 'metrics'));
  card.append(metrics([
    ['Annual production', `${number.format(production)} ${productionUnit}`],
    ['Annual OPEX', currency.format(opex)],
    ['Annual revenue', currency.format(revenue)],
    ['Annual operating profit', currency.format(profit)],
    ['Annual heat fraction', percent.format(heatFraction)],
  ], 'metrics expanded'));
  return card;
}

export function renderPanel(panel, selected, scenarios, source, radiusKm) {
  const { site, coordinates } = selected;
  const properties = site.properties;
  const isCandidatePoint = Boolean(coordinates);
  const title = isCandidatePoint ? 'Candidate location' : properties.name;
  const kind = { facilities: properties.type, grid: 'Grid connection', water: properties.type }[properties.layer];
  const overview = element('div', 'location');
  const heading = element('h2', '', title);
  heading.tabIndex = -1;
  overview.append(element('p', 'location-kind', kind), heading);
  if (properties.layer !== 'water') {
    const capacity = properties.layer === 'grid' ? properties.available_load_mw : properties.facility_mw;
    const label = properties.layer === 'grid' ? 'Estimated maximum facility load' : 'Facility electrical capacity';
    overview.append(metrics([[label, capacity == null ? 'Unknown' : `${number.format(capacity)} MW`]], 'location-metrics'));
    if (properties.layer === 'grid') {
      const coordinateText = coordinates ? ` · Fictional coordinates ${coordinates[1].toFixed(4)}, ${coordinates[0].toFixed(4)}` : '';
      overview.append(element('p', 'source', `${properties.name} · ${properties.capacity_status} capacity · ${radiusKm} km search radius${coordinateText}`));
    }
  } else {
    overview.append(element('p', 'source', `Supply access: ${properties.access_status}. Proximity does not establish legal access.`));
  }
  overview.append(element('p', 'source', source));

  const opportunities = element('section', 'opportunities');
  opportunities.append(element('h3', '', 'Waste heat opportunities'),
    element('p', 'source', 'Illustrative estimates for each option, evaluated individually.'));
  const cards = element('div', 'cards');
  cards.append(...evaluateDemo(site.id, scenarios, isCandidatePoint).map(buildCard));
  opportunities.append(cards);
  panel.replaceChildren(overview, opportunities);
  panel.setAttribute('aria-busy', 'false');
}
