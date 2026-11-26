export const SOLAR_SOURCE = 'https://power.larc.nasa.gov/docs/services/api/temporal/climatology/';

export const REQUIRED_EVIDENCE = {
  solution_mining: 'Needs a verified operating solution mine, compatible heat demand, and a feasible pipe route.',
  biofuel: 'Needs an available municipal organic waste stream and a confirmed digestion and heat-use plan.',
  district_heating: 'Needs nearby buildings or a network with documented seasonal demand and compatible heat.',
  desalination: 'Needs a viable seawater intake, brine discharge, freshwater buyer, and compatible process heat.',
  biomass_drying: 'Needs available wet biomass, known moisture content, and compatible drying temperatures.',
  greenhouse: 'Needs usable land, irrigation access, seasonal heating demand, and a crop market.',
};

export function spirulinaScreen(config, annualSolar, precision, solarSource = SOLAR_SOURCE, waterCount = 0) {
  const { min_solar_kwh_m2_day: minimum, max_slope_pct: maxSlope } = config;
  const solarPass = Number.isFinite(annualSolar) ? annualSolar >= minimum : null;
  const siteSolarFail = solarPass === false && precision === 'campus';
  return {
    status: siteSolarFail ? 'ineligible' : 'unknown',
    checks: [
      ['Sunlight', solarPass === null ? 'No solar reading available' :
        `${annualSolar.toFixed(2)} kWh/m²/day · ${solarPass ? 'meets' : 'below'} the ${minimum} screening threshold${precision === 'campus' ? '' : ' at this area reference point'}.`, solarSource],
      ['Slope and usable land', `Needs a suitable parcel with slope ≤ ${maxSlope}% and enough usable area. No parcel assessment is available.`],
      ['Water supply', waterCount > 0
        ? `${waterCount} monitoring records were returned near this reference point. Usable volume and legal access are unverified.`
        : 'Needs a documented supply, usable volume and legal access. No site supply has been verified.'],
      ['Climate and waste heat', 'Needs suitable seasonal growing conditions and documented heat temperature and capacity. These inputs are unverified.'],
    ],
  };
}
