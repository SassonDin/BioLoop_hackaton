export const OPTIONS = [
  ['spirulina', 'Spirulina', 'spiral'],
  ['solution_mining', 'Solution mining', 'pick'],
  ['biofuel', 'Municipal organic waste biofuel', 'flame'],
  ['district_heating', 'District heating', 'buildings'],
  ['desalination', 'Seawater desalination', 'drop'],
  ['biomass_drying', 'Industrial biomass drying', 'wind'],
  ['greenhouse', 'Greenhouse agriculture', 'plant'],
];

export function economics(capex, revenue, opex) {
  if (![capex, revenue, opex].every(Number.isFinite)) return { profit: null, payback: null };
  const profit = revenue - opex;
  return { profit, payback: profit > 0 ? capex / profit : null };
}

export function evaluateDemo(locationId, scenarios, isCandidatePoint = false) {
  const options = isCandidatePoint ? {} : scenarios[locationId] ?? {};
  return OPTIONS.map(([id, name, icon]) => ({
    id, name, icon,
    ...(options[id] ?? { status: 'unknown', reason: 'Insufficient evidence in this scenario.' }),
  }));
}
