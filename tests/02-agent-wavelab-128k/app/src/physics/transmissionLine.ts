/**
 * Проводные линии передачи: коэффициент отражения, КСВ,
 * обратные потери, стоячая волна, падающая/отражённая/суммарная волна.
 */

/**
 * Коэффициент отражения: Gamma = (Z_L - Z_0) / (Z_L + Z_0).
 * Особые случаи: Z_L = 0 (КЗ) -> -1; Z_L = +Infinity (обрыв) -> +1.
 */
export function reflectionCoefficient(zLoadOhm: number, z0Ohm: number): number {
  if (!(z0Ohm > 0)) return NaN;
  if (zLoadOhm === 0) return -1;
  if (!Number.isFinite(zLoadOhm)) {
    return zLoadOhm > 0 ? 1 : NaN;
  }
  if (zLoadOhm < 0) return NaN;
  return (zLoadOhm - z0Ohm) / (zLoadOhm + z0Ohm);
}

/** Модуль |Gamma| с учётом особые случаев и ограничения [0; 1]. */
export function reflectionMagnitude(zLoadOhm: number, z0Ohm: number): number {
  const g = Math.abs(reflectionCoefficient(zLoadOhm, z0Ohm));
  if (!Number.isFinite(g)) return 1;
  return Math.min(1, g);
}

/**
 * КСВ = (1 + |Gamma|) / (1 - |Gamma|);
 * Infinity при |Gamma| >= 1 (КЗ или обрыв).
 */
export function vswr(zLoadOhm: number, z0Ohm: number): number {
  const m = reflectionMagnitude(zLoadOhm, z0Ohm);
  if (m >= 1) return Infinity;
  return (1 + m) / (1 - m);
}

/** Доля отражённой мощности |Gamma|^2 (0..1). */
export function reflectedPowerFraction(zLoadOhm: number, z0Ohm: number): number {
  const m = reflectionMagnitude(zLoadOhm, z0Ohm);
  return m * m;
}

/** Доля принятой (переданной в нагрузку) мощности 1 - |Gamma|^2 (0..1). */
export function deliveredPowerFraction(zLoadOhm: number, z0Ohm: number): number {
  return 1 - reflectedPowerFraction(zLoadOhm, z0Ohm);
}

/** Обратные потери RL = -20*log10(|Gamma|), дБ; Infinity при |Gamma| = 0. */
export function returnLossDb(zLoadOhm: number, z0Ohm: number): number {
  const m = reflectionMagnitude(zLoadOhm, z0Ohm);
  if (m <= 0) return Infinity;
  if (m >= 1) return 0;
  return -20 * Math.log10(m);
}

export interface StandingWaveSample {
  /** Позиция вдоль линии, метры (0 — источник, L — нагрузка). */
  x: number;
  /** Падающая волна. */
  incident: number;
  /** Отражённая волна. */
  reflected: number;
  /** Суперпозиция (стоячая волна). */
  total: number;
}

/**
 * Мгновенная стоячая волна при фиксированной фазе источника:
 * U(x) = exp(-alpha*x/2) * [sin(k*x') + |Gamma|*sin(k*x' + phi)],
 * где x' = L - x — расстояние до нагрузки, phi = arg(Gamma) = 0 или pi.
 * alpha — затухание кабеля, дБ на длину L.
 */
export function standingWaveSample(
  xM: number,
  lineLengthM: number,
  wavelengthM: number,
  gamma: number,
  attenuationDb: number,
): StandingWaveSample {
  if (!(wavelengthM > 0) || lineLengthM <= 0) {
    return { x: xM, incident: 0, reflected: 0, total: 0 };
  }
  const k = (2 * Math.PI) / wavelengthM;
  const distToLoad = lineLengthM - xM;
  const alphaNp = (attenuationDb / 20) * Math.LN10;
  const envSrc = Math.exp(-alphaNp * (xM / lineLengthM));
  const envInc = Math.exp((-alphaNp * distToLoad) / lineLengthM);
  const m = Math.abs(gamma);
  const phase = gamma < 0 ? Math.PI : 0;
  const incident = envInc * Math.sin(k * distToLoad);
  const reflected = envInc * m * Math.sin(k * distToLoad + phase);
  return { x: xM, incident, reflected, total: (incident + reflected) * envSrc };
}

/**
 * Бегущие волны при произвольной фазе источника (для анимации).
 * ξ = L − x — расстояние до нагрузки:
 * падающая: sin(φ − kξ), отражённая: |Γ|·sin(φ + kξ + argΓ),
 * argΓ = 0 при Γ ≥ 0 (обрыв: на нагрузке пучность) и π при Γ < 0
 * (КЗ: на нагрузке узел). Огибающие — затухание по пути прохождения.
 */
export function travelingWaveAt(
  xM: number,
  lineLengthM: number,
  wavelengthM: number,
  gamma: number,
  attenuationDb: number,
  phase: number,
): StandingWaveSample {
  if (!(wavelengthM > 0) || lineLengthM <= 0) {
    return { x: xM, incident: 0, reflected: 0, total: 0 };
  }
  const k = (2 * Math.PI) / wavelengthM;
  const xi = lineLengthM - xM;
  const alphaNp = (attenuationDb / 20) * Math.LN10;
  const envInc = Math.exp((-alphaNp * xM) / lineLengthM);
  const envRef = Math.exp((-alphaNp * (xM + 2 * xi)) / lineLengthM);
  const m = Math.abs(gamma);
  const phaseGamma = gamma < 0 ? Math.PI : 0;
  const incident = envInc * Math.sin(phase - k * xi);
  const reflected = envRef * m * Math.sin(phase + k * xi + phaseGamma);
  return { x: xM, incident, reflected, total: incident + reflected };
}

/**
 * Отражение одиночного импульса, пришедшего в нагрузку:
 * амплитуда отразившегося импульса = Gamma * A (знак учитывает КЗ/обрыв).
 */
export function reflectedImpulseAmplitude(
  incidentAmplitude: number,
  zLoadOhm: number,
  z0Ohm: number,
): number {
  return reflectionCoefficient(zLoadOhm, z0Ohm) * incidentAmplitude;
}

/** Гауссов импульс: A * exp(-((x - x0)^2) / (2*sigma^2)). */
export function gaussianPulse(
  x: number,
  x0: number,
  sigma: number,
  amplitude: number,
): number {
  if (!(sigma > 0)) return 0;
  const d = x - x0;
  return amplitude * Math.exp(-(d * d) / (2 * sigma * sigma));
}