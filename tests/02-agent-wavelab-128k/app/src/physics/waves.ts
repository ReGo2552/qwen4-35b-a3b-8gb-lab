/**
 * Физика волн: скорость, длина волны, электрическая цепь U-I-P.
 * Чистые функции, без React и DOM.
 */

/** Скорость света в вакууме, м/с. */
export const C_LIGHT = 299_792_458;

export type MediumKind = "air" | "vacuum" | "cable";

export interface Medium {
  readonly id: MediumKind;
  readonly label: string;
  /** Скорость распространения, м/с. */
  readonly speed: number;
}

export const MEDIA: Record<MediumKind, Medium> = {
  air: { id: "air", label: "Воздух (звук)", speed: 343 },
  vacuum: { id: "vacuum", label: "Вакуум / эфир (радио)", speed: C_LIGHT },
  cable: { id: "cable", label: "Медный кабель", speed: 0.66 * C_LIGHT },
};

/** Период колебаний, с: T = 1 / f. */
export function period(fHz: number): number {
  if (!(fHz > 0)) return Infinity;
  return 1 / fHz;
}

/** Длина волны, м: lambda = v / f. */
export function wavelength(fHz: number, speedMs: number): number {
  if (!(fHz > 0) || !(speedMs > 0)) return NaN;
  return speedMs / fHz;
}

/** Момент напряжения на синусе: U(t) = U0 * sin(2*pi*f*t). */
export function voltageAt(t: number, fHz: number, amplitudeV: number): number {
  return amplitudeV * Math.sin(2 * Math.PI * fHz * t);
}

/** Мгновенный ток resistive-нагрузки: I(t) = U(t) / R. */
export function currentAt(uV: number, resistanceOhm: number): number {
  if (!(resistanceOhm > 0)) return 0;
  return uV / resistanceOhm;
}

/** Мгновенная мощность: P(t) = U(t)^2 / R (демонстрация E ~ A^2). */
export function powerAt(uV: number, resistanceOhm: number): number {
  if (!(resistanceOhm > 0)) return 0;
  return (uV * uV) / resistanceOhm;
}

/** Смещение частицы звука: s(x,t) = A*sin(k*x - w*t). */
export function soundParticleDisplacement(
  x: number,
  t: number,
  fHz: number,
  amplitudeM: number,
): number {
  if (!(fHz > 0) || !(amplitudeM > 0)) return 0;
  const k = (2 * Math.PI * 343) / fHz;
  const w = 2 * Math.PI * fHz;
  return amplitudeM * Math.sin(k * x - w * t);
}

/** Поле E поперечной ЭМ-волны: E(y, t) = E0 * sin(k*y - w*t). */
export function emFieldE(
  y: number,
  t: number,
  fHz: number,
  e0: number,
): number {
  if (!(fHz > 0)) return 0;
  const w = 2 * Math.PI * fHz;
  const k = w / C_LIGHT;
  return e0 * Math.sin(k * y - w * t);
}

/** Поле B перпендикулярно E и со сдвиг по фазе 90° во времени (стоячая привязка k*x-w*t). */
export function emFieldB(
  y: number,
  t: number,
  fHz: number,
  b0: number,
): number {
  if (!(fHz > 0)) return 0;
  const w = 2 * Math.PI * fHz;
  const k = w / C_LIGHT;
  return b0 * Math.sin(k * y - w * t);
}

/** Размер полуволновой антенны, м. */
export function halfWaveAntenna(fHz: number, speedMs: number): number {
  const lam = wavelength(fHz, speedMs);
  return Number.isFinite(lam) ? lam / 2 : NaN;
}

/** Перевод дБм в милливатты: P_mW = 10^(P_dBm/10). */
export function dbmToMilliwatt(pDbm: number): number {
  return Math.pow(10, pDbm / 10);
}

/** Перевод милливатт в дБм (защита от логарифма нуля). */
export function milliwattToDbm(pMw: number): number {
  if (!(pMw > 0)) return -Infinity;
  return 10 * Math.log10(pMw);
}