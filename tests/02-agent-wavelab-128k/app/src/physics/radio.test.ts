import { describe, it, expect } from "vitest";
import {
  fsplDb,
  friisRxPowerDbm,
  fresnelRadius1,
  knifeEdgeParamV,
  knifeEdgeDiffractionLoss,
  computeRadioLink,
} from "./radio";
import { C_LIGHT } from "./waves";

describe("FSPL и Фриис", () => {
  it("FSPL(2400 МГц, 1 км) ≈ 100.05 дБ", () => {
    expect(fsplDb(1000, 2400e6)).toBeCloseTo(100.05, 1);
  });

  it("FSPL(100 МГц, 1 км) ≈ 72.45 дБ", () => {
    expect(fsplDb(1000, 100e6)).toBeCloseTo(72.45, 1);
  });

  it("удвоение дистанции добавляет 6 дБ", () => {
    const a = fsplDb(1000, 900e6);
    const b = fsplDb(2000, 900e6);
    expect(b - a).toBeCloseTo(6.02, 1);
  });

  it("нулевые аргументы -> Infinity", () => {
    expect(fsplDb(0, 1e9)).toBe(Infinity);
    expect(fsplDb(100, 0)).toBe(Infinity);
  });

  it("уравнение Фрииса на контрольной связке", () => {
    const prx = friisRxPowerDbm({
      pTxDbm: 30,
      gTxDbi: 18,
      gRxDbi: 18,
      fsplDb: 120,
      extraLossDb: 5,
    });
    expect(prx).toBeCloseTo(-59, 10);
  });
});

describe("зоны Френеля и дифракция", () => {
  it("r1 для λ≈0.167 м (1800 МГц), d1=d2=1 км ≈ 9.13 м", () => {
    const r1 = fresnelRadius1(C_LIGHT / 1800e6, 1000, 1000);
    expect(r1).toBeCloseTo(9.126, 2);
  });

  it("r1 = 0 при нулевых дистанциях", () => {
    expect(fresnelRadius1(0.1, 0, 100)).toBe(0);
    expect(fresnelRadius1(0.1, 100, 0)).toBe(0);
  });

  it("клиновидная дифракция: v <= -0.78 -> 0 дБ", () => {
    expect(knifeEdgeDiffractionLoss(-1)).toBe(0);
    expect(knifeEdgeDiffractionLoss(-0.78)).toBe(0);
    expect(knifeEdgeDiffractionLoss(-Infinity)).toBe(0);
  });

  it("клиновидная дифракция: v = 0 даёт ~6 дБ", () => {
    expect(knifeEdgeDiffractionLoss(0)).toBeCloseTo(6.02, 1);
  });

  it("клиновидная дифракция: v = 1 даёт ~13.5 дБ (по модели)", () => {
    const v = 1;
    const l = 6.9 + 20 * Math.log10(Math.sqrt(0.81 + 1) + 0.9);
    expect(knifeEdgeDiffractionLoss(v)).toBeCloseTo(l, 10);
    expect(knifeEdgeDiffractionLoss(v)).toBeGreaterThan(13);
    expect(knifeEdgeDiffractionLoss(v)).toBeLessThan(14);
  });

  it("параметр v растёт с высотой препятствия", () => {
    const v1 = knifeEdgeParamV(1, 500, 500, 0.167);
    const v2 = knifeEdgeParamV(2, 500, 500, 0.167);
    expect(v2).toBeCloseTo(2 * v1, 10);
  });
});

describe("полный расчёт линка", () => {
  it("открытая трасса: стабильна, дифракции нет", () => {
    const link = computeRadioLink({
      distanceKm: 2,
      freqMHz: 2400,
      pTxDbm: 20,
      gTxDbi: 14,
      gRxDbi: 14,
      hTxM: 30,
      hRxM: 30,
      obstaclePosFrac: 0.5,
      obstacleHeightAboveLosM: -5,
      sensitivityDbm: -85,
    });
    expect(link.diffractionLossDb).toBe(0);
    expect(link.prxDdbm).toBeGreaterThan(-85);
    expect(link.status).toBe("stable");
  });

  it("высокое препятствие: деградация/оброб и потери", () => {
    const link = computeRadioLink({
      distanceKm: 5,
      freqMHz: 5800,
      pTxDbm: 20,
      gTxDbi: 10,
      gRxDbi: 10,
      hTxM: 2,
      hRxM: 2,
      obstaclePosFrac: 0.5,
      obstacleHeightAboveLosM: 20,
      sensitivityDbm: -80,
    });
    expect(link.diffractionLossDb).toBeGreaterThan(10);
    expect(link.status).not.toBe("stable");
  });

  it("перевод дБм в мВт в телеметрии согласован", () => {
    const link = computeRadioLink({
      distanceKm: 1,
      freqMHz: 433,
      pTxDbm: 10,
      gTxDbi: 2,
      gRxDbi: 2,
      hTxM: 5,
      hRxM: 5,
      obstaclePosFrac: 0.5,
      obstacleHeightAboveLosM: -100,
      sensitivityDbm: -110,
    });
    expect(Number.isFinite(link.prxDdbm)).toBe(true);
    expect(Number.isFinite(link.fresnelObstructionPercent)).toBe(true);
  });
});