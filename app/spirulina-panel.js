import { sizePond, waterHeatingMw } from './spirulina.js';

const format = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 });

export function pondPanel({ el, link, site, climate, config, approachC }) {
  const model = config.pond_screen;
  const section = el('section', '', 'pond-model');
  section.append(el('h4', `${model.target_c}°C pond sizing`));
  const ambient = el('p', Number.isFinite(climate?.ambientC)
    ? `Annual average air temperature: ${format.format(climate.ambientC)}°C.`
    : 'Annual average air temperature unavailable.', 'source');
  if (Number.isFinite(climate?.ambientC)) ambient.append(' ', link('NASA POWER', climate.source));
  section.append(ambient);

  const fields = el('div', '', 'pond-fields');
  const addField = (group, caption, initial, min) => {
    const label = el('label', caption);
    const input = el('input');
    input.type = 'number';
    input.step = 'any';
    input.min = min;
    input.value = initial;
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
  const source = el('p', '', 'source');
  let userInputs = false;

  function update() {
    const deliveredMw = heat.valueAsNumber;
    const supplyC = supply.valueAsNumber;
    const result = sizePond({
      ambientC: climate?.ambientC, deliveredMw, supplyC,
      targetC: model.target_c, approachC, lossWm2K: model.effective_loss_w_m2_k,
    });
    source.textContent = !userInputs
      ? 'Workbook reference scenario. Site-specific delivered heat is unverified.'
      : 'User-entered heat scenario. Use heat delivered at the pond after pipe and exchanger losses.';
    const messages = {
      unknown: 'No estimate with the available inputs.',
      'no-heating-limit': 'The annual average meets the target. This model gives no heating-based area limit.',
      'insufficient-heat': `0 ha supported by these heat inputs. Supply must exceed ${model.target_c + approachC}°C and delivered heat must be positive.`,
      estimated: `${format.format(result.areaHa)} ha heat-limited surface area · modeled loss ${format.format(result.lossWm2)} W/m²`,
    };
    output.textContent = messages[result.status];
  }

  fields.addEventListener('input', () => {
    userInputs = true;
    update();
  });
  const converter = el('details', '', 'pond-flow');
  const flowFields = el('div', '', 'pond-fields');
  const flow = addField(flowFields, 'Water flow at pond (m³/h)', '', 0);
  const returnWater = addField(flowFields, 'Hot-loop return (°C)', '', 0);
  const apply = el('button', 'Use water-loop output');
  apply.type = 'button';
  const flowStatus = el('p', '', 'source');
  flowStatus.setAttribute('role', 'status');
  apply.addEventListener('click', () => {
    const mw = waterHeatingMw({
      flowM3h: flow.valueAsNumber, supplyC: supply.valueAsNumber, returnC: returnWater.valueAsNumber,
      targetC: model.target_c, approachC,
    });
    if (mw === null) {
      flowStatus.textContent = 'Enter the flow, supply and a return temperature no higher than the supply.';
      return;
    }
    heat.value = mw;
    userInputs = true;
    flowStatus.textContent = 'Converted from water flow and usable temperature drop at the pond.';
    update();
  });
  converter.append(el('summary', 'Calculate MWth from water flow'), flowFields, apply, flowStatus);
  section.append(fields, source, output, converter, el('p',
    `Uses ${model.effective_loss_w_m2_k} W/m²·K as an uncalibrated effective loss coefficient. Annual-average screening only. Seasonal peaks, evaporation and solar gains need a separate heat balance. Buildable area also depends on land and water access.`, 'source'));
  update();
  return section;
}
