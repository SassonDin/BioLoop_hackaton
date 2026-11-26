import { sizePond, waterHeatingMw } from './spirulina.js';
import { icon } from './icons.js';

const format = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function pondPanel({ el, link, site, climate, config, approachC }) {
  const model = config.pond_screen;
  const section = el('section', '', 'pond-model');
  const heading = el('h4', `${format.format(model.target_c)}°C pond sizing`);
  const pool = el('span', '', 'check-icon');
  pool.innerHTML = icon('drop');
  heading.prepend(pool);
  const ambient = el('div', '', 'pond-metric');
  ambient.append(el('strong', Number.isFinite(climate?.ambientC) ? `${format.format(climate.ambientC)}°C` : '—'));
  ambient.append(climate?.source ? link('Annual air average', climate.source) : el('span', 'Annual air average'));
  const loss = el('div', '', 'pond-metric');
  const lossValue = el('strong');
  loss.append(lossValue, el('span', 'Modeled heat loss'));
  const metrics = el('div', '', 'pond-metrics');
  metrics.append(ambient, loss);

  const fields = el('div', '', 'pond-fields');
  const addField = (group, caption, initial, min) => {
    const label = el('label', caption);
    const input = el('input');
    input.type = 'number';
    input.step = 'any';
    input.min = min;
    input.value = Number.isFinite(initial) ? initial.toFixed(2) : '';
    input.addEventListener('blur', () => {
      if (!Number.isFinite(input.valueAsNumber)) return;
      const rounded = input.valueAsNumber.toFixed(2);
      const changed = Number(rounded) !== input.valueAsNumber;
      input.value = rounded;
      if (changed) input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    label.append(input);
    group.append(label);
    return input;
  };
  const referenceMw = site.referenceHeatMw ?? model.reference_delivered_mwth;
  const referenceSupply = site.referenceSupplyC ?? model.reference_supply_c;
  const heat = addField(fields, 'Delivered heat (MWth)', referenceMw, 0);
  const supply = addField(fields, 'Hot-water supply (°C)', referenceSupply, 0);
  const output = el('output', '', 'pond-result');
  output.setAttribute('aria-live', 'polite');
  const areaValue = el('strong', '', 'pond-area');
  const areaLabel = el('span', '', 'pond-area-label');
  output.append(areaValue, areaLabel);
  const source = el('span', '', 'pond-source');
  const inputsHeader = el('div', '', 'pond-input-header');
  inputsHeader.append(el('h4', 'Heat inputs'), source);
  let userInputs = false;

  function update() {
    const deliveredMw = heat.valueAsNumber;
    const supplyC = supply.valueAsNumber;
    const result = sizePond({
      ambientC: climate?.ambientC, deliveredMw, supplyC,
      targetC: model.target_c, approachC, lossWm2K: model.effective_loss_w_m2_k,
    });
    source.textContent = userInputs ? 'Your inputs' : 'Reference only';
    areaValue.textContent = result.areaHa == null ? '—' : `${format.format(result.areaHa)} ha`;
    const labels = {
      unknown: 'Heat-limited area unavailable',
      'no-heating-limit': 'No heating limit at annual average',
      'insufficient-heat': deliveredMw === 0 ? 'No delivered heat' : `Supply must exceed ${format.format(model.target_c + approachC)}°C`,
      estimated: 'Heat-limited pond area',
    };
    areaLabel.textContent = labels[result.status];
    lossValue.textContent = result.lossWm2 == null ? '—' : `${format.format(result.lossWm2)} W/m²`;
  }

  fields.addEventListener('input', (event) => {
    userInputs = true;
    if (event.target === heat) useWaterLoop = false;
    if (useWaterLoop) applyWaterLoop();
    else update();
  });
  const converter = el('details', '', 'pond-flow');
  const flowFields = el('div', '', 'pond-fields');
  const flow = addField(flowFields, 'Water flow at pond (m³/h)', '', 0);
  const returnWater = addField(flowFields, 'Hot-loop return (°C)', '', 0);
  const apply = el('button', 'Use water-loop output');
  apply.type = 'button';
  const flowStatus = el('p', '', 'source');
  flowStatus.setAttribute('role', 'status');
  let useWaterLoop = false;
  function applyWaterLoop() {
    const mw = waterHeatingMw({
      flowM3h: flow.valueAsNumber, supplyC: supply.valueAsNumber, returnC: returnWater.valueAsNumber,
      targetC: model.target_c, approachC,
    });
    if (mw === null) {
      flowStatus.textContent = 'Enter flow and valid supply and return temperatures.';
      if (useWaterLoop) {
        heat.value = '';
        update();
      }
      return;
    }
    heat.value = mw.toFixed(2);
    useWaterLoop = true;
    userInputs = true;
    flowStatus.textContent = `${format.format(mw)} MWth applied.`;
    update();
  }
  apply.addEventListener('click', applyWaterLoop);
  flowFields.addEventListener('input', () => {
    if (useWaterLoop) applyWaterLoop();
  });
  converter.append(el('summary', 'Calculate from water flow'), flowFields, apply, flowStatus);
  const notes = el('details', '', 'pond-notes');
  notes.append(el('summary', 'Model assumptions'), el('p',
    `Use flow and hot-side supply and return temperatures measured at the pond heat exchanger. Use delivered heat after pipe losses. Site heat is unverified. The assumed loss coefficient is ${format.format(model.effective_loss_w_m2_k)} W/m²·K. Seasonal peaks, evaporation, solar gains, land and water access need separate checks.`, 'source'));
  section.append(heading, output, metrics, inputsHeader, fields, converter, notes);
  update();
  return section;
}
