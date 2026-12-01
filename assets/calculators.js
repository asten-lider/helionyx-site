(function () {
  'use strict';
  const form = document.querySelector('[data-calculator]');
  if (!form || !window.HELIONYX_CALCULATORS) return;
  const math = window.HELIONYX_CALCULATORS, kind = form.dataset.calculator;
  const result = document.getElementById('calculation-result'), error = document.getElementById('calculation-error');
  const fmt = n => new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 }).format(n);
  const val = name => {
    const input = form.elements.namedItem(name);
    if (!input || input.value.trim() === '') throw new RangeError('Заполните обязательные поля.');
    const n = Number(input.value);
    if (!Number.isFinite(n)) throw new RangeError('Введите конечное число.');
    return n;
  };
  const text = (id, value) => { document.getElementById(id).textContent = value; };
  const presets = {
    fridge: [[80, 1, 30, 400]], light: [[10, 4, 100, 10]], router: [[10, 1, 100, 10]],
    tv: [[70, 1, 100, null]], laptop: [[60, 1, 100, null]],
    camping: [[10, 2, 100, 10], [10, 1, 100, 10]],
    rv: [[80, 1, 30, 400], [10, 4, 100, 10], [60, 1, 50, null]]
  };
  let rowId = 0;
  function addLoad(values) {
    const rows = document.getElementById('loads');
    if (rows.children.length >= 20) return;
    const row = document.createElement('div'); row.className = 'load-row';
    rowId += 1;
    const labels = ['Мощность, Вт', 'Количество приборов', 'Работа за час, %', 'Пусковая мощность, Вт (если известна)'];
    const mins = [0, 1, 0, 0], maxs = [1000000, 1000, 100, 10000000];
    labels.forEach((label, i) => {
      const wrap = document.createElement('label'); wrap.textContent = label;
      const input = document.createElement('input'); input.type = 'number'; input.min = mins[i]; input.max = maxs[i]; input.step = i === 1 ? '1' : 'any'; input.name = 'load-' + rowId + '-' + i;
      input.dataset.loadField = i; input.required = i !== 3; input.inputMode = 'decimal'; input.value = values[i] == null ? '' : values[i];
      wrap.appendChild(input); row.appendChild(wrap);
    });
    const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = 'Удалить потребитель';
    remove.addEventListener('click', () => { row.remove(); invalidate(); }); row.appendChild(remove); rows.appendChild(row);
  }
  function invalidate() { result.hidden = true; error.hidden = true; document.getElementById("calculation-placeholder").hidden = false; }
  if (kind === 'autonomy') {
    addLoad(presets.fridge[0]);
    document.getElementById('add-load').addEventListener('click', () => { addLoad([10, 1, 100, null]); invalidate(); });
    document.getElementById('preset').addEventListener('change', e => {
      if (!presets[e.target.value]) return;
      document.getElementById('loads').replaceChildren(); presets[e.target.value].forEach(addLoad); invalidate();
    });
  }
  form.querySelectorAll('[data-range-output]').forEach(input => {
    const update = () => { document.getElementById(input.dataset.rangeOutput).textContent = input.value + '%'; };
    input.addEventListener('input', update); update();
  });
  form.addEventListener('input', invalidate); form.addEventListener('change', invalidate);
  form.addEventListener('invalid', invalidate, true);
  form.addEventListener('submit', e => {
    e.preventDefault(); invalidate();
    try {
      if (kind === 'autonomy') {
        const loads = Array.from(document.querySelectorAll('.load-row')).map(row => {
          const inputs = row.querySelectorAll('input');
          return { watts: val(inputs[0].name), quantity: val(inputs[1].name), duty: val(inputs[2].name) / 100, peakWatts: inputs[3].value === '' ? null : val(inputs[3].name) };
        });
        const r = math.autonomy({ voltage: val('voltage'), ampHours: val('ampHours'), batteryCount: val('batteryCount'), connection: form.elements.connection.value,
          depth: val('depth') / 100, efficiency: val('efficiency') / 100, idleW: val('idleW'), useInverter: form.elements.useInverter.checked,
          bmsLimit: form.elements.bmsLimit.value === '' ? null : val('bmsLimit'), loads });
        text('result-main', r.runtimeHours === null ? 'Нет расхода энергии' : fmt(r.runtimeHours) + ' ч');
        text('result-nominal', fmt(r.nominalWh) + ' Вт·ч'); text('result-usable', fmt(r.usableWh) + ' Вт·ч');
        text('result-average', fmt(r.averageLoadW) + ' Вт'); text('result-draw', fmt(r.batteryDrawW) + ' Вт');
        text('result-current', fmt(r.continuousPerBatteryA) + ' А на батарею'); text('result-bank', fmt(r.bankVoltage) + ' В');
        text('result-warning', (r.continuousExceedsLimit ? 'Внимание: расчётный ток при одновременной работе превышает введённый непрерывный ток BMS. ' : '') +
          (r.peakExceedsContinuousLimit ? 'Оценка пуска выше непрерывного лимита: отдельно проверьте допустимый пиковый ток и его длительность. ' : '') +
          (r.peakUnknown ? 'Пусковая мощность части приборов неизвестна. ' : '') + 'Оценка с указанными пусками: ' + fmt(r.knownPeakPerBatteryA) + ' А на батарею. Это не проверка совместимости; нужны подтверждённые ограничения BMS, инвертора, проводки и температуры.');
        document.getElementById('energy-bar').style.width = val('depth') + '%';
      } else if (kind === 'energy') {
        const r = math.compare({ voltage: val('voltageA'), capacity: val('capacityA'), unit: form.elements.unitA.value }, { voltage: val('voltageB'), capacity: val('capacityB'), unit: form.elements.unitB.value });
        text('result-main', fmt(r.aWh) + ' Вт·ч'); text('result-second', fmt(r.bWh) + ' Вт·ч');
        text('result-ratio', r.ratio === null ? 'Отношение не определено при нулевой энергии A.' : 'B / A = ' + fmt(r.ratio) + '. Разница B − A: ' + fmt(r.differenceWh) + ' Вт·ч.');
        const max = Math.max(r.aWh, r.bWh);
        document.getElementById('energy-bar-a').style.width = (max ? r.aWh / max * 100 : 0) + '%';
        document.getElementById('energy-bar-b').style.width = (max ? r.bWh / max * 100 : 0) + '%';
      } else {
        const r = math.solar({ voltage: val('voltage'), ampHours: val('ampHours'), startSoc: val('startSoc'), targetSoc: val('targetSoc'), panelW: val('panelW'), efficiency: val('efficiency') / 100, sunHours: val('sunHours') });
        text('result-main', r.effectiveHours === null ? 'Нет мощности зарядки' : fmt(r.effectiveHours) + ' солнечных ч');
        text('result-needed', fmt(r.neededWh) + ' Вт·ч'); text('result-daily', fmt(r.dailyWh) + ' Вт·ч/день');
        text('result-days', r.equivalentDays === null ? 'При этих условиях зарядка невозможна.' : fmt(r.equivalentDays) + ' эквивалентных солнечных дней. Это не прогноз календарной даты.');
      }
      result.hidden = false;
      document.getElementById("calculation-placeholder").hidden = true;
      result.focus({ preventScroll: true });
      window.HELIONYX_ANALYTICS?.goal('calculator_calculate', { calculator: kind });
    } catch (err) { error.textContent = err instanceof RangeError ? err.message : 'Не удалось рассчитать. Проверьте значения.'; error.hidden = false; }
  });
  form.querySelector('[type=submit]').disabled = false;
})();
