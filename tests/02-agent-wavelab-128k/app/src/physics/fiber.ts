/**
 * Оптоволокно: закон Снеллиуса, критический угол, числовая апертура,
 * затухание по окнам прозрачности, уширение импульса из-за дисперсии.
 */

/** Закон Снеллиуса: угол преломления, рад. NaN, если TIR (нет решения). */
export function snellRefractedAngle(
  theta1Rad: number,
  n1: number,
  n2: number,
): number {
  const sinT2 = (n1 * Math.sin(theta1Rad)) / n2;
  if (!Number.isFinite(sinT2) || n2 <= 0) return NaN;
  if (Math.abs(sinT2) > 1) return NaN;
  return Math.asin(sinT2);
}

/**
 * Критический угол (от нормали), рад: theta_c = arcsin(n2 / n1).
 * NAN при n1 <= n2 — полное внутреннее отражение невозможно.
 */
export function criticalAngleRad(n1: number, n2: number): number {
  if (n1 <= n2 || n2 <= 0) return NaN;
  return Math.asin(n2 / n1);
}

/** Числовая апертура: NA = sqrt(max(0, n1^2 - n2^2)). */
export function numericalAperture(n1: number, n2: number): number {
  if (n1 <= 0 || n2 <= 0) return 0;
  return Math.sqrt(Math.max(0, n1 * n1 - n2 * n2));
}

/** Угол приёма волокна, рад: arcsin(min(1, NA)); для NA > 1 -> pi/2. */
export function acceptanceAngleRad(n1: number, n2: number): number {
  const na = numericalAperture(n1, n2);
  return Math.asin(Math.min(1, na));
}

/** Окна прозрачности: затухание дБ/км по длине волны, нм. */
export interface FiberWindow {
  readonly wavelengthNm: number;
  readonly label: string;
  readonly attenuationDbPerKm: number;
}

export const FIBER_WINDOWS: FiberWindow[] = [
  { wavelengthNm: 850, label: "850 нм (мультимод)", attenuationDbPerKm: 2.5 },
  { wavelengthNm: 1310, label: "1310 нм (одномод)", attenuationDbPerKm: 0.35 },
  { wavelengthNm: 1550, label: "1550 нм (одномод, магистральный)", attenuationDbPerKm: 0.2 },
];

/** Затухание сигнала на дистанции: L_total = alpha * km, дБ. */
export function fiberAttenuationDb(alphaDbPerKm: number, lengthKm: number): number {
  if (!(lengthKm > 0)) return 0;
  if (!(alphaDbPerKm > 0)) return 0;
  return alphaDbPerKm * lengthKm;
}

/** Относительная выходная мощность после затухания: 10^(-L_dB/10). */
export function fiberOutputPowerFraction(attenuationDb: number): number {
  return Math.pow(10, -attenuationDb / 10);
}

/**
 * Уширение гауссова импульса: sigma_out = sqrt(sigma_in^2 + (D * L)^2).
 * D — параметр дисперсии (умовные ед. на км), L — км.
 */
export function pulseBroadening(
  sigmaIn: number,
  dispersionNsPerKm: number,
  lengthKm: number,
): number {
  if (!(sigmaIn > 0)) return NaN;
  const spread = Math.abs(dispersionNsPerKm) * Math.max(0, lengthKm);
  return Math.sqrt(sigmaIn * sigmaIn + spread * spread);
}

/**
 * Точка траектории луча внутри волокна для Canvas-трассировки.
 * Возвращает сегменты отражений от границы сердцевина/оболочка.
 * coreHalfWidth — полуширина сердцевины (м/модельные ед.).
 */
export interface RaySegment {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

/**
 * Трассировка луча в сердцевине (модельные ед.).
 * angleToAxisRad — угол луча к оси волокна.
 * Условие полного внутреннего отражения: угол падения от нормали
 * (pi/2 - angleToAxis) больше критического, т.е. angleToAxis < criticalAngleFromAxis.
 * Если условие не выполняется — луч идёт по прямой без отражений (leaked = true)
 * и выходит за сердцевину в оболочку.
 */
export function traceCoreRay(
  coreHalfWidth: number,
  length: number,
  angleToAxisRad: number,
  criticalAngleFromAxisRad: number,
): { segments: RaySegment[]; leaked: boolean } {
  const segments: RaySegment[] = [];
  if (!(coreHalfWidth > 0) || !(length > 0)) return { segments, leaked: false };

  const tanA = Math.tan(angleToAxisRad);
  if (!Number.isFinite(tanA) || tanA < 0 || angleToAxisRad >= Math.PI / 2) {
    return { segments: [{ x1: 0, y1: 0, x2: length, y2: coreHalfWidth * 3 }], leaked: true };
  }

  const tirPossible = Number.isFinite(criticalAngleFromAxisRad) &&
    angleToAxisRad < criticalAngleFromAxisRad;

  if (!tirPossible) {
    // Луч доходит до стенки и преломляется в оболочку: сегмент — до точки входа на границу.
    const xWall = tanA > 0 ? coreHalfWidth / tanA : Infinity;
    const xEnd = Math.min(length, xWall);
    segments.push({ x1: 0, y1: 0, x2: xEnd, y2: Math.min(coreHalfWidth, xEnd * tanA) });
    return { segments, leaked: true };
  }

  if (tanA === 0) {
    segments.push({ x1: 0, y1: 0, x2: length, y2: 0 });
    return { segments, leaked: false };
  }

  let x = 0;
  let y = 0;
  let dir = 1;
  let guard = 0;
  while (x < length && guard < 200) {
    guard++;
    const dxToWall = ((dir > 0 ? coreHalfWidth - y : coreHalfWidth + y) / tanA);
    if (x + dxToWall >= length) {
      const dy = (length - x) * tanA;
      segments.push({ x1: x, y1: y, x2: length, y2: y + dir * dy });
      break;
    }
    segments.push({ x1: x, y1: y, x2: x + dxToWall, y2: y + dir * dxToWall * tanA });
    x += dxToWall;
    y = dir > 0 ? coreHalfWidth : -coreHalfWidth;
    dir = -dir;
  }
  return { segments, leaked: false };
}