/**
 * Радиораспространение: FSPL, уравнение Фрииса, зоны Френеля,
 * дифракционные потери по модели «острого клина» ITU-R P.526.
 */

import { C_LIGHT } from "./waves";

/**
 * Потери в свободном пространстве, дБ:
 * FSPL = 20*log10(d_м) + 20*log10(f_Гц) + 20*log10(4*pi/c).
 */
export function fsplDb(distanceM: number, freqHz: number): number {
  if (!(distanceM > 0) || !(freqHz > 0)) return Infinity;
  return (
    20 * Math.log10(distanceM) +
    20 * Math.log10(freqHz) +
    20 * Math.log10((4 * Math.PI) / C_LIGHT)
  );
}

export interface FriisInput {
  /** Мощность передатчика, дБм. */
  pTxDbm: number;
  /** Усиление transmitting-антенны, дБи. */
  gTxDbi: number;
  /** Усиление приёмной антенны, дБи. */
  gRxDbi: number;
  /** Потери в свободном пространстве, дБ. */
  fsplDb: number;
  /** Прочие потери (дифракция, атмосфера), дБ. */
  extraLossDb?: number;
}

/** Уравнение Фрииса: P_rx = P_tx + G_tx + G_rx - FSPL - L_diff. */
export function friisRxPowerDbm(input: FriisInput): number {
  const extra = input.extraLossDb ?? 0;
  return (
    input.pTxDbm +
    input.gTxDbi +
    input.gRxDbi -
    input.fsplDb -
    extra
  );
}

/**
 * Радиус 1-й зоны Френеля в точке препятствия, м:
 * r1 = sqrt(lambda * d1 * d2 / (d1 + d2)), distances в метрах.
 */
export function fresnelRadius1(
  wavelengthM: number,
  d1M: number,
  d2M: number,
): number {
  if (!(wavelengthM > 0) || d1M <= 0 || d2M <= 0) return 0;
  return Math.sqrt((wavelengthM * d1M * d2M) / (d1M + d2M));
}

/** Высота линии LOS в точке x (доли дистанции) между двумя антеннами. */
export function losHeightAt(xFrac: number, hTxM: number, hRxM: number): number {
  return hTxM + (hRxM - hTxM) * xFrac;
}

/**
 * Параметр дифракции v = h * sqrt(2*(d1+d2)/(lambda*d1*d2)),
 * h — возвышение препятствия над LOS (м), d1,d2 — метры.
 */
export function knifeEdgeParamV(
  hM: number,
  d1M: number,
  d2M: number,
  wavelengthM: number,
): number {
  if (d1M <= 0 || d2M <= 0 || !(wavelengthM > 0)) return 0;
  return hM * Math.sqrt((2 * (d1M + d2M)) / (wavelengthM * d1M * d2M));
}

/**
 * Дифракционные потери ITU-R P.526 («острый клин»), дБ:
 * при v > -0.78: L = 6.9 + 20*log10(sqrt((v-0.1)^2+1) + v - 0.1), иначе 0.
 */
export function knifeEdgeDiffractionLoss(v: number): number {
  if (!Number.isFinite(v) || v <= -0.78) return 0;
  const a = v - 0.1;
  return 6.9 + 20 * Math.log10(Math.sqrt(a * a + 1) + a);
}

export interface LinkStatus {
  fsplDb: number;
  fresnel1M: number;
  /** Перекрытие 1-й зоны Френеля препятствием, % (0..>100). */
  fresnelObstructionPercent: number;
  diffractionLossDb: number;
  prxDdbm: number;
  /** Запас на замирание: P_rx - порог чувствительности, дБ. */
  fadeMarginDb: number;
  status: "stable" | "degraded" | "broken";
}

export interface RadioLinkParams {
  /** Дистанция, км. */
  distanceKm: number;
  /** Частота, МГц. */
  freqMHz: number;
  /** Мощность передатчика, дБм. */
  pTxDbm: number;
  /** Усиление антенны передатчика, дБи. */
  gTxDbi: number;
  /** Усиление антенны приёмника, дБи. */
  gRxDbi: number;
  /** Высота мачты передатчика, м. */
  hTxM: number;
  /** Высота мачты приёмника, м. */
  hRxM: number;
  /** Позиция препятствия по трассе, доля 0..1. */
  obstaclePosFrac: number;
  /** Возвышение препятствия над LOS, м (>0 — мешает). */
  obstacleHeightAboveLosM: number;
  /** Порог чувствительности приёмника, дБм. */
  sensitivityDbm: number;
}

/** Полный расчёт радиомоста с препятствием. */
export function computeRadioLink(p: RadioLinkParams): LinkStatus {
  const dM = Math.max(0, p.distanceKm) * 1000;
  const fHz = Math.max(0, p.freqMHz) * 1e6;
  const lambda = fHz > 0 ? C_LIGHT / fHz : 0;

  const fspl = fsplDb(dM, fHz);
  const d1M = dM * p.obstaclePosFrac;
  const d2M = dM * (1 - p.obstaclePosFrac);
  const r1 = fresnelRadius1(lambda, d1M, d2M);
  // Для перекрытия зоны берём только положительную часть высоты,
  // но параметр дифракции v считает по знаковой высоте (obstacle ниже LOS не дифрагирует).
  const hSigned = p.obstacleHeightAboveLosM;
  const hAbove = Math.max(0, hSigned);
  const obstruction = r1 > 0 ? (hAbove / r1) * 100 : 0;
  const v = knifeEdgeParamV(hSigned, d1M, d2M, lambda);
  const lDiff = knifeEdgeDiffractionLoss(v);

  const prx = friisRxPowerDbm({
    pTxDbm: p.pTxDbm,
    gTxDbi: p.gTxDbi,
    gRxDbi: p.gRxDbi,
    fsplDb: Number.isFinite(fspl) ? fspl : 0,
    extraLossDb: lDiff,
  });
  const fadeMargin = prx - p.sensitivityDbm;

  let status: LinkStatus["status"] = "stable";
  if (!Number.isFinite(prx) || fadeMargin < 0) status = "broken";
  else if (fadeMargin < 10) status = "degraded";

  return {
    fsplDb: fspl,
    fresnel1M: r1,
    fresnelObstructionPercent: obstruction,
    diffractionLossDb: lDiff,
    prxDdbm: prx,
    fadeMarginDb: fadeMargin,
    status,
  };
}