import { describe, it, expect } from "vitest";
import {
  checkAntennaMission,
  checkRadioBridgeMission,
  checkImpedanceMission,
  checkModemMission,
  suggestFrequencyForAntenna,
  wavelengthInMedium,
  MISSIONS,
} from "./missions";

describe("миссия: антенна в корпусе", () => {
  it("300 МГц в эфире: λ/2 = 0.5 м не влезает в 30 см", () => {
    const r = checkAntennaMission({ freqMHz: 300, mediumId: "vacuum", enclosureCm: 30 });
    expect(r.passed).toBe(false);
  });

  it("600 МГц в эфире: λ/2 = 0.25 м влезает в 30 см", () => {
    const r = checkAntennaMission({ freqMHz: 600, mediumId: "vacuum", enclosureCm: 30 });
    expect(r.passed).toBe(true);
    expect(r.antennaLengthM).toBeCloseTo(0.2498, 3);
  });

  it("suggestFrequency: λ/2 = 0.15 м в эфире ≈ 999.3 МГц", () => {
    const f = suggestFrequencyForAntenna(0.15, "vacuum");
    expect(f).toBeCloseTo(999.308e6, -3);
  });

  it("wavelengthInMedium: FM 100 МГц в эфире ≈ 3.0 м", () => {
    expect(wavelengthInMedium(100, "vacuum")).toBeCloseTo(3.0, 1);
  });
});

describe("миссия: радиомост", () => {
  it("чистая трасса с большим запасом проходит", () => {
    const r = checkRadioBridgeMission({
      distanceKm: 2,
      freqMHz: 2400,
      pTxDbm: 30,
      gTxDbi: 24,
      gRxDbi: 24,
      hTxM: 30,
      hRxM: 30,
      obstaclePosFrac: 0.5,
      obstacleHeightAboveLosM: -20,
      sensitivityDbm: -80,
    });
    expect(r.passed).toBe(true);
  });

  it("низкий мост с препятствием не проходит", () => {
    const r = checkRadioBridgeMission({
      distanceKm: 10,
      freqMHz: 5800,
      pTxDbm: 10,
      gTxDbi: 8,
      gRxDbi: 8,
      hTxM: 1,
      hRxM: 1,
      obstaclePosFrac: 0.5,
      obstacleHeightAboveLosM: 10,
      sensitivityDbm: -70,
    });
    expect(r.passed).toBe(false);
  });
});

describe("миссия: согласование", () => {
  it("Z_L = Z_0 проходит", () => {
    const r = checkImpedanceMission(52, 50);
    expect(r.passed).toBe(true);
  });

  it("обрыв не проходит", () => {
    const r = checkImpedanceMission(Infinity, 50);
    expect(r.passed).toBe(false);
    expect(Number.isFinite(r.vswr)).toBe(false);
  });

  it("100 Ом на 50 Ом не проходит (КСВ=2)", () => {
    const r = checkImpedanceMission(100, 50);
    expect(r.passed).toBe(false);
    expect(r.vswr).toBeCloseTo(2, 6);
  });
});

describe("миссия: модем", () => {
  it("QPSK 20 МГц при SNR 30 дБ берёт 40 Мбит/с с BER~0", () => {
    const r = checkModemMission({
      kind: "qpsk",
      bandwidthMhz: 20,
      snrDb: 30,
      targetMbps: 40,
    });
    expect(r.passed).toBe(true);
    expect(r.bitrateMbps).toBeCloseTo(40, 6);
  });

  it("16-QAM не может превысить предел Шеннона", () => {
    const r = checkModemMission({
      kind: "qam16",
      bandwidthMhz: 20,
      snrDb: 10,
      targetMbps: 200,
    });
    expect(r.passed).toBe(false);
    expect(r.bitrateMbps).toBe(80);
    expect(r.capacityMbps).toBeLessThan(r.bitrateMbps);
  });

  it("реестр миссий содержит 4 задачи", () => {
    expect(MISSIONS).toHaveLength(4);
    expect(new Set(MISSIONS.map((m) => m.id)).size).toBe(4);
  });
});