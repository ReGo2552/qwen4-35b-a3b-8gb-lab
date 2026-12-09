/**
 * Инженерные миссии: условия задач и автоматическая проверка
 * решений через функции src/physics.
 */

import { halfWaveAntenna, wavelength, MEDIA } from "./waves";
import { computeRadioLink, type RadioLinkParams } from "./radio";
import { vswr, reflectedPowerFraction } from "./transmissionLine";
import { shannonCapacity, theoreticalBer, MODULATIONS, type ModulationKind } from "./modulation";

export interface Mission {
  readonly id: string;
  readonly title: string;
  readonly statement: string;
  readonly hint: string;
  check: () => { passed: boolean; details: string };
}

/** Миссия 1: полуволновая антенна укладывается в габарит корпуса. */
export interface AntennaMissionInput {
  /** Частота, МГц. */
  freqMHz: number;
  /** Среда распространения. */
  mediumId: keyof typeof MEDIA;
  /** Габарит корпуса (доступная длина), см. */
  enclosureCm: number;
}

export function checkAntennaMission(input: AntennaMissionInput): {
  passed: boolean;
  antennaLengthM: number;
  enclosureM: number;
  details: string;
} {
  const medium = MEDIA[input.mediumId] ?? MEDIA.air;
  const len = halfWaveAntenna(input.freqMHz * 1e6, medium.speed);
  const enclosureM = input.enclosureCm / 100;
  const passed = Number.isFinite(len) && len <= enclosureM && len > 0;
  const details = passed
    ? `Антенна ${(len * 100).toFixed(1)} см ≤ габарита ${input.enclosureCm} см — условие выполнено.`
    : `Антенна ${Number.isFinite(len) ? (len * 100).toFixed(1) : "—"} см не помещается в ${input.enclosureCm} см. Уменьшите частоту или выберите среду с меньшей скоростью.`;
  return { passed, antennaLengthM: len, enclosureM, details };
}

/** Миссия 2: радиомост с запасом на замирание и чистой зоной Френеля. */
export function checkRadioBridgeMission(
  params: RadioLinkParams,
): { passed: boolean; fadeMarginDb: number; fresnelPercent: number; details: string } {
  const link = computeRadioLink(params);
  const passed =
    link.fadeMarginDb >= 15 &&
    link.fresnelObstructionPercent < 40 &&
    Number.isFinite(link.prxDdbm);
  const details = passed
    ? `Fade Margin ${link.fadeMarginDb.toFixed(1)} дБ ≥ 15 дБ, зона Френеля перекрыта на ${link.fresnelObstructionPercent.toFixed(0)}% < 40%.`
    : `Требуется: Fade Margin ≥ 15 дБ и перекрытие 1-й зоны Френеля < 40%. Сейчас: ${link.fadeMarginDb.toFixed(1)} дБ и ${link.fresnelObstructionPercent.toFixed(0)}%.`;
  return {
    passed,
    fadeMarginDb: link.fadeMarginDb,
    fresnelPercent: link.fresnelObstructionPercent,
    details,
  };
}

/** Миссия 3: согласование линии до КСВ < 1.2 и отражения < 1%. */
export function checkImpedanceMission(
  zLoadOhm: number,
  z0Ohm: number,
): { passed: boolean; vswr: number; reflectedPercent: number; details: string } {
  const v = vswr(zLoadOhm, z0Ohm);
  const refl = reflectedPowerFraction(zLoadOhm, z0Ohm) * 100;
  const passed = v < 1.2 && refl < 1;
  const details = passed
    ? `КСВ = ${v.toFixed(2)} < 1.2, отражённая мощность ${refl.toFixed(2)}% < 1%.`
    : `КСВ = ${Number.isFinite(v) ? v.toFixed(2) : "∞"}, отражение ${refl.toFixed(1)}%. Подберите Z_L ближе к Z_0.`;
  return { passed, vswr: v, reflectedPercent: refl, details };
}

/** Миссия 4: модуляция и полоса под целевую скорость при BER < 1e-4. */
export interface ModemMissionInput {
  kind: ModulationKind;
  /** Полоса, МГц. */
  bandwidthMhz: number;
  /** SNR, дБ. */
  snrDb: number;
  /** Целевая скорость, Мбит/с. */
  targetMbps: number;
}

export function checkModemMission(input: ModemMissionInput): {
  passed: boolean;
  bitrateMbps: number;
  capacityMbps: number;
  ber: number;
  details: string;
} {
  const bHz = input.bandwidthMhz * 1e6;
  const rateBps = bHz * MODULATIONS[input.kind].bitsPerSymbol;
  const capacityBps = shannonCapacity(bHz, input.snrDb);
  const ber = theoreticalBer(input.kind, input.snrDb);
  const meetsTarget = rateBps / 1e6 >= input.targetMbps;
  const withinShannon = rateBps <= capacityBps * 1.0001;
  const berOk = ber < 1e-4;
  const passed = meetsTarget && withinShannon && berOk;
  const details = passed
    ? `Скорость ${(rateBps / 1e6).toFixed(1)} Мбит/с ≥ ${input.targetMbps} Мбит/с, BER = ${ber.toExponential(1)} < 1e-4, предел Шеннона ${(capacityBps / 1e6).toFixed(1)} Мбит/с не нарушен.`
    : `Цель ${input.targetMbps} Мбит/с: скорость ${(rateBps / 1e6).toFixed(1)} Мбит/с, BER ${ber.toExponential(1)}, Шеннон ${(capacityBps / 1e6).toFixed(1)} Мбит/с. Нужны выше SNR, полоса или модуляция.`;
  return { passed, bitrateMbps: rateBps / 1e6, capacityMbps: capacityBps / 1e6, ber, details };
}

/** Все миссии для реестра (описательная часть; проверки — функции выше). */
export const MISSIONS: Mission[] = [
  {
    id: "antenna",
    title: "Антенна в корпусе",
    statement:
      "Подберите частоту и среду так, чтобы полуволновая антенна λ/2 уложилась в габарит корпуса.",
    hint: "λ = v / f: чем выше частота, тем короче антенна. В кабеле скорость в ~680 раз меньше, чем в эфире.",
    check: () => ({ passed: false, details: "Задайте параметры в симуляторе миссии." }),
  },
  {
    id: "radio-bridge",
    title: "Радиомост через холм",
    statement:
      "Настройте радиомост так, чтобы Fade Margin ≥ 15 дБ и перекрытие 1-й зоны Френеля < 40%.",
    hint: "Поднимите мачты или снизьте частоту; следите за параметром дифракции v.",
    check: () => ({ passed: false, details: "Задайте параметры в симуляторе миссии." }),
  },
  {
    id: "impedance",
    title: "Согласование линии",
    statement:
      "Согласуйте линию передачи до КСВ < 1.2 и доли отражённой мощности < 1%.",
    hint: "Γ = (Z_L − Z_0)/(Z_L + Z_0): когда Z_L = Z_0, отражения нет вовсе.",
    check: () => ({ passed: false, details: "Задайте Z_L в симуляторе миссии." }),
  },
  {
    id: "modem",
    title: "Скоростной модем",
    statement:
      "Подберите модуляцию и полосу под заданный SNR: целевая скорость, BER < 1e-4, без нарушения предела Шеннона.",
    hint: "C = B·log2(1+SNR): нельзя получить скорость выше ёмкости канала при любой модуляции.",
    check: () => ({ passed: false, details: "Задайте параметры в симуляторе миссии." }),
  },
];

/** Проверка: укладывается ли λ/2 в габарит (для кнопки «Применить в лаборатории»). */
export function suggestFrequencyForAntenna(
  targetLengthM: number,
  mediumId: keyof typeof MEDIA,
): number {
  const medium = MEDIA[mediumId] ?? MEDIA.air;
  if (!(targetLengthM > 0)) return NaN;
  // lambda/2 = target => lambda = 2*target => f = v / (2*target)
  return medium.speed / (2 * targetLengthM);
}

/** Длина волны в выбранной среде (обёртка для UI-миссий). */
export function wavelengthInMedium(freqMHz: number, mediumId: keyof typeof MEDIA): number {
  const medium = MEDIA[mediumId] ?? MEDIA.air;
  return wavelength(freqMHz * 1e6, medium.speed);
}