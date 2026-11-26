export function sizePond({ ambientC, deliveredMw, supplyC, targetC, approachC, lossWm2K }) {
  if (![ambientC, deliveredMw, supplyC, targetC, approachC, lossWm2K].every(Number.isFinite)
      || deliveredMw < 0 || lossWm2K <= 0 || approachC < 0) return { status: 'unknown' };
  if (ambientC >= targetC) return { status: 'no-heating-limit' };
  if (!deliveredMw || supplyC <= targetC + approachC) return { status: 'insufficient-heat', areaHa: 0 };
  const lossWm2 = lossWm2K * (targetC - ambientC);
  return { status: 'estimated', lossWm2, areaHa: deliveredMw * 1000000 / lossWm2 / 10000 };
}

export function waterHeatingMw({ flowM3h, supplyC, returnC, targetC, approachC }) {
  if (![flowM3h, supplyC, returnC, targetC, approachC].every(Number.isFinite)
      || flowM3h < 0 || returnC > supplyC || approachC < 0) return null;
  const usableDeltaC = Math.max(0, supplyC - Math.max(returnC, targetC + approachC));
  return 4.18 * flowM3h * usableDeltaC / 3600;
}
