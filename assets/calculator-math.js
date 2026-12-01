(function (root) {
  "use strict";
  function number(value, min, max, label, integer) {
    if (typeof value !== "number" || !Number.isFinite(value) || value < min || value > max || (integer && !Number.isInteger(value))) {
      throw new RangeError("Проверьте поле «" + label + "»: допустимо от " + min + " до " + max + (integer ? ", целое число." : "."));
    }
    return value;
  }
  function checked(result) {
    if (Object.values(result).some(v => typeof v === "number" && !Number.isFinite(v))) throw new RangeError("Результат вне диапазона. Проверьте слишком малые или большие значения.");
    return result;
  }
  function energy(voltage, capacity, unit) {
    number(voltage, 0.001, 1000, "Напряжение");
    number(capacity, 0, 1000000000, "Ёмкость");
    if (!["Ah", "mAh"].includes(unit)) throw new RangeError("Выберите А·ч или мА·ч.");
    return voltage * capacity / (unit === "mAh" ? 1000 : 1);
  }
  function compare(a, b) {
    const aWh = energy(a.voltage, a.capacity, a.unit), bWh = energy(b.voltage, b.capacity, b.unit);
    return checked({ aWh, bWh, differenceWh: bWh - aWh, ratio: aWh > 0 ? bWh / aWh : null });
  }
  function autonomy(input) {
    const v = number(input.voltage, .001, 1000, "Напряжение"), ah = number(input.ampHours, .001, 1000000, "Ёмкость А·ч");
    const count = number(input.batteryCount, 1, 100, "Количество аккумуляторов", true);
    const depth = number(input.depth, 0, 1, "Глубина разряда");
    const efficiency = number(input.efficiency, .01, 1, "КПД инвертора");
    const idle = number(input.idleW, 0, 1000000, "Собственное потребление инвертора");
    if (!["parallel", "series"].includes(input.connection)) throw new RangeError("Выберите схему расчёта батарей.");
    if (!Array.isArray(input.loads) || input.loads.length < 1 || input.loads.length > 20) throw new RangeError("Добавьте от 1 до 20 потребителей.");
    let average = 0, allOn = 0, peak = 0, peakUnknown = false;
    input.loads.forEach(load => {
      const watts = number(load.watts, 0, 1000000, "Мощность потребителя");
      const quantity = number(load.quantity, 1, 1000, "Количество приборов", true);
      const duty = number(load.duty, 0, 1, "Доля времени работы");
      if (load.peakWatts != null) number(load.peakWatts, watts, 10000000, "Пусковая мощность");
      average += watts * quantity * duty;
      if (duty > 0) {
        allOn += watts * quantity;
        peak += (load.peakWatts == null ? watts : load.peakWatts) * quantity;
        if (watts > 0 && load.peakWatts == null) peakUnknown = true;
      }
    });
    const eta = input.useInverter === false ? 1 : efficiency, idleW = input.useInverter === false ? 0 : idle;
    const nominalWh = v * ah * count, usableWh = nominalWh * depth;
    const batteryDrawW = average / eta + idleW;
    const continuousPerBatteryA = (allOn / eta + idleW) / (v * count);
    const knownPeakPerBatteryA = (peak / eta + idleW) / (v * count);
    const bmsLimit = input.bmsLimit == null ? null : number(input.bmsLimit, .001, 100000, "Подтверждённый ток BMS");
    return checked({ nominalWh, usableWh, averageLoadW: average, batteryDrawW,
      runtimeHours: batteryDrawW > 0 ? usableWh / batteryDrawW : null,
      bankVoltage: input.connection === "series" ? v * count : v,
      continuousPerBatteryA, knownPeakPerBatteryA, peakUnknown,
      continuousExceedsLimit: bmsLimit != null && continuousPerBatteryA > bmsLimit,
      peakExceedsContinuousLimit: bmsLimit != null && knownPeakPerBatteryA > bmsLimit });
  }
  function solar(input) {
    const nominalWh = energy(input.voltage, input.ampHours, "Ah");
    const start = number(input.startSoc, 0, 100, "Начальный заряд"), target = number(input.targetSoc, start, 100, "Целевой заряд");
    const panelW = number(input.panelW, 0, 1000000, "Мощность панелей"), efficiency = number(input.efficiency, .01, 1, "Эффективность системы");
    const sunHours = number(input.sunHours, 0, 24, "Эффективные солнечные часы");
    const neededWh = nominalWh * (target - start) / 100, effectivePowerW = panelW * efficiency;
    const dailyWh = effectivePowerW * sunHours;
    return checked({ nominalWh, neededWh, effectivePowerW, dailyWh,
      effectiveHours: neededWh === 0 ? 0 : effectivePowerW > 0 ? neededWh / effectivePowerW : null,
      equivalentDays: neededWh === 0 ? 0 : dailyWh > 0 ? neededWh / dailyWh : null });
  }
  const api = { energy, compare, autonomy, solar };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.HELIONYX_CALCULATORS = api;
})(typeof window !== "undefined" ? window : globalThis);
