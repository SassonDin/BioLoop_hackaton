export const SOLAR_SOURCE = 'https://power.larc.nasa.gov/docs/services/api/temporal/climatology/';

export function spirulinaScreen(config, annualSolar, precision, solarSource = SOLAR_SOURCE, waterCount = 0) {
  const { min_solar_kwh_m2_day: minimum, max_slope_pct: maxSlope } = config;
  const solarPass = Number.isFinite(annualSolar) ? annualSolar >= minimum : null;
  const siteSolarFail = solarPass === false && precision === 'campus';
  return {
    status: siteSolarFail ? 'ineligible' : 'unknown',
    solarPass,
    checks: [
      { label: 'Sunlight', glyph: 'sun', value: solarPass === null ? null : annualSolar.toFixed(2), unit: 'kWh/m²/day',
        note: solarPass === null ? '' : `${solarPass ? '✓' : 'Below'} ${minimum.toFixed(2)} minimum`,
        source: solarPass === null ? null : solarSource, muted: solarPass === null },
      { label: 'Land slope', glyph: 'slope', value: `≤ ${maxSlope.toFixed(2)}%`, note: 'Target · parcel unverified' },
      { label: 'Water', glyph: 'drop', value: waterCount > 0 ? waterCount : null,
        unit: 'monitoring sites', note: 'Supply unverified', muted: !waterCount },
      { label: 'Climate and heat', glyph: 'flame', note: 'Seasonal fit and heat supply unverified', muted: true },
    ],
  };
}
