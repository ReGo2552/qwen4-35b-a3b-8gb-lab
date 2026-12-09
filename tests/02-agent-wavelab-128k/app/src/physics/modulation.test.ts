import { describe, it, expect } from "vitest";
import {
  MODULATIONS,
  constellationPoints,
  bitsToGraySymbolIndex,
  makeUniformRng,
  boxMuller,
  awgnReceive,
  decideSymbols,
  empiricalBer,
  erfc,
  theoreticalBer,
  shannonCapacity,
  bitRate,
  spectralEfficiency,
} from "./modulation";

describe("созвездия", () => {
  it("число точек: BPSK=2, QPSK=4, 16-QAM=16", () => {
    expect(constellationPoints("bpsk")).toHaveLength(2);
    expect(constellationPoints("qpsk")).toHaveLength(4);
    expect(constellationPoints("qam16")).toHaveLength(16);
  });

  it("средняя энергия символа ≈ 1 для всех схем", () => {
    for (const kind of ["bpsk", "qpsk", "qam16"] as const) {
      const pts = constellationPoints(kind);
      const meanE =
        pts.reduce((s, p) => s + p.i * p.i + p.q * p.q, 0) / pts.length;
      expect(meanE).toBeCloseTo(1, 6);
    }
  });

  it("Gray: индексы 0,1,2,3 -> 0,1,3,2", () => {
    expect(bitsToGraySymbolIndex("qpsk", [false, false])).toBe(0);
    expect(bitsToGraySymbolIndex("qpsk", [false, true])).toBe(1);
    expect(bitsToGraySymbolIndex("qpsk", [true, false])).toBe(3);
    expect(bitsToGraySymbolIndex("qpsk", [true, true])).toBe(2);
  });
});

describe("Бокс–Мюллер и ГСЧ", () => {
  it("u1 = 0 не ломает логарифм", () => {
    const { g1, g2 } = boxMuller(0, 0.5);
    expect(Number.isFinite(g1)).toBe(true);
    expect(Number.isFinite(g2)).toBe(true);
  });

  it("u2 = 1 даёт g2 = 0", () => {
    const { g1, g2 } = boxMuller(0.5, 1);
    expect(g1).not.toBe(0);
    expect(g2).toBeCloseTo(0, 10);
  });

  it("rng в (0; 1]", () => {
    const rng = makeUniformRng(42);
    for (let i = 0; i < 1000; i++) {
      const u = rng();
      expect(u).toBeGreaterThan(0);
      expect(u).toBeLessThanOrEqual(1);
    }
  });
});

describe("BER и Шеннон", () => {
  it("Шеннон: B=20 МГц, SNR=10 дБ -> ≈ 69.19 Мбит/с", () => {
    const c = shannonCapacity(20e6, 10);
    expect(c / 1e6).toBeCloseTo(69.19, 1);
  });

  it("отрицательный SNR даёт малую ёмкость, но конечную", () => {
    expect(shannonCapacity(1e6, -10)).toBeGreaterThan(0);
    expect(shannonCapacity(1e6, -10)).toBeLessThan(1e6);
    expect(shannonCapacity(0, 10)).toBe(0);
  });

  it("эмулированная связь при высоком SNR: BER ≈ 0", () => {
    const rng = makeUniformRng(7);
    const tx = Array.from({ length: 2000 }, () => Math.floor(rng() * 4));
    const { rxI, rxQ } = awgnReceive("qpsk", tx, 30, rng);
    const rx = decideSymbols("qpsk", rxI, rxQ);
    expect(empiricalBer("qpsk", tx, rx)).toBe(0);
  });

  it("при низком SNR BER растёт", () => {
    const rng = makeUniformRng(99);
    const tx = Array.from({ length: 4000 }, () => Math.floor(rng() * 4));
    const { rxI, rxQ } = awgnReceive("qpsk", tx, 0, rng);
    const rx = decideSymbols("qpsk", rxI, rxQ);
    const ber = empiricalBer("qpsk", tx, rx);
    expect(ber).toBeGreaterThan(0.05);
    expect(ber).toBeLessThan(0.4);
  });

  it("QPSK: эмпирическая битовая BER согласуется с теорией", () => {
    const rng = makeUniformRng(1234);
    const tx = Array.from({ length: 20000 }, () => Math.floor(rng() * 4));
    const { rxI, rxQ } = awgnReceive("qpsk", tx, 8, rng);
    const rx = decideSymbols("qpsk", rxI, rxQ);
    const emp = empiricalBer("qpsk", tx, rx);
    const theo = theoreticalBer("qpsk", 8);
    expect(emp / theo).toBeGreaterThan(0.4);
    expect(emp / theo).toBeLessThan(2.5);
  });

  it("16-QAM: эмпирическая битовая BER согласуется с теорией", () => {
    const rng = makeUniformRng(777);
    const tx = Array.from({ length: 20000 }, () => Math.floor(rng() * 16));
    const { rxI, rxQ } = awgnReceive("qam16", tx, 12, rng);
    const rx = decideSymbols("qam16", rxI, rxQ);
    const emp = empiricalBer("qam16", tx, rx);
    const theo = theoreticalBer("qam16", 12);
    expect(emp / theo).toBeGreaterThan(0.5);
    expect(emp / theo).toBeLessThan(2);
  });

  it("теоретическая BER убывает с SNR и лежит в [0,1]", () => {
    expect(theoreticalBer("bpsk", 0)).toBeGreaterThan(theoreticalBer("bpsk", 10));
    expect(theoreticalBer("qam16", 30)).toBeLessThan(1e-6);
    expect(theoreticalBer("bpsk", -50)).toBeLessThanOrEqual(1);
    expect(Number.isNaN(theoreticalBer("bpsk", -Infinity))).toBe(false);
  });

  it("erfc(0) = 1, erfc(∞) = 0", () => {
    expect(erfc(0)).toBeCloseTo(1, 6);
    expect(erfc(6)).toBeCloseTo(0, 8);
  });

  it("битовая скорость и эффективность", () => {
    expect(bitRate(1e6, "bpsk")).toBe(1e6);
    expect(bitRate(1e6, "qpsk")).toBe(2e6);
    expect(bitRate(1e6, "qam16")).toBe(4e6);
    expect(spectralEfficiency("qam16")).toBe(4);
    expect(MODULATIONS.qpsk.bitsPerSymbol).toBe(2);
  });
});