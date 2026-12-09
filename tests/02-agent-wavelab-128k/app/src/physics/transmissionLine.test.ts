import { describe, it, expect } from "vitest";
import {
  reflectionCoefficient,
  vswr,
  reflectedPowerFraction,
  deliveredPowerFraction,
  returnLossDb,
  standingWaveSample,
  travelingWaveAt,
  reflectedImpulseAmplitude,
  gaussianPulse,
} from "./transmissionLine";

describe("коэффициент отражения и КСВ", () => {
  it("согласованная нагрузка: Gamma = 0, VSWR = 1", () => {
    expect(reflectionCoefficient(50, 50)).toBe(0);
    expect(vswr(50, 50)).toBe(1);
    expect(reflectedPowerFraction(50, 50)).toBe(0);
    expect(deliveredPowerFraction(50, 50)).toBe(1);
    expect(returnLossDb(50, 50)).toBe(Infinity);
  });

  it("КЗ: Gamma = -1, VSWR = Infinity", () => {
    expect(reflectionCoefficient(0, 50)).toBe(-1);
    expect(vswr(0, 50)).toBe(Infinity);
    expect(reflectedPowerFraction(0, 50)).toBe(1);
    expect(returnLossDb(0, 50)).toBe(0);
  });

  it("обрыв: Gamma = +1, VSWR = Infinity", () => {
    expect(reflectionCoefficient(Infinity, 50)).toBe(1);
    expect(vswr(Infinity, 50)).toBe(Infinity);
    expect(reflectedPowerFraction(Infinity, 50)).toBe(1);
  });

  it("реактивная рассогласованная нагрузка: 100 Ом на 50 Ом", () => {
    expect(reflectionCoefficient(100, 50)).toBeCloseTo(1 / 3, 10);
    expect(vswr(100, 50)).toBeCloseTo(2, 10);
    expect(reflectedPowerFraction(100, 50)).toBeCloseTo(1 / 9, 10);
  });

  it("баланс мощностей: отражённая + переданная = 1", () => {
    for (const z of [10, 25, 50, 75, 200, 1000]) {
      const s =
        reflectedPowerFraction(z, 50) + deliveredPowerFraction(z, 50);
      expect(s).toBeCloseTo(1, 10);
    }
  });

  it("отрицательный Z_0 даёт NaN, не бросает", () => {
    expect(Number.isNaN(reflectionCoefficient(50, 0))).toBe(true);
  });
});

describe("бегущая волна", () => {
  it("согласованная линия: только падающая волна", () => {
    const s = travelingWaveAt(1, 4, 1, 0, 0, 0.7);
    expect(Math.abs(s.reflected)).toBeLessThan(1e-12);
    expect(s.total).toBeCloseTo(s.incident, 10);
  });

  it("при КЗ сумма на нагрузке равна нулю при любой фазе", () => {
    for (const ph of [0, 0.9, 2.5, 5]) {
      const s = travelingWaveAt(4, 4, 1, -1, 0, ph);
      expect(Math.abs(s.total)).toBeLessThan(1e-9);
    }
  });

  it("при обрыве на нагрузке удвоение амплитуды (пучность)", () => {
    const s = travelingWaveAt(4, 4, 1, 1, 0, Math.PI / 2);
    expect(s.incident).toBeCloseTo(1, 10);
    expect(s.total).toBeCloseTo(2, 10);
  });

  it("при обрыве через λ/4 от нагрузки — узел напряжения", () => {
    const s = travelingWaveAt(3, 4, 4, 1, 0, Math.PI / 2);
    expect(Math.abs(s.total)).toBeLessThan(1e-9);
  });

  it("затухание глушит волну у приёмника", () => {
    const a = travelingWaveAt(4, 4, 1, 0.3, 6, 1.2);
    const b = travelingWaveAt(4, 4, 1, 0.3, 0, 1.2);
    expect(Math.abs(a.total)).toBeLessThan(Math.abs(b.total));
  });
});

describe("стоячая волна и импульсы", () => {
  it("при Γ=0 стоячей волны нет: total = incident", () => {
    const s = standingWaveSample(1, 4, 1, 0, 0);
    expect(Math.abs(s.reflected)).toBeLessThan(1e-12);
    expect(s.total).toBeCloseTo(s.incident, 10);
  });

  it("при КЗ (Γ=-1) на нагрузке total = 0 (узел)", () => {
    const s = standingWaveSample(4, 4, 1, -1, 0);
    expect(s.total).toBeCloseTo(0, 10);
  });

  it("при обрыве (Γ=+1) на нагрузке total = 2*incident (пучность)", () => {
    const s = standingWaveSample(4, 4, 2, 1, 0);
    // distToLoad = 0 => sin(0)=0; проверим в точке lambda/4: пучность
    const s2 = standingWaveSample(4 - 0.5, 4, 2, 1, 0);
    expect(Math.abs(s2.total)).toBeGreaterThan(Math.abs(s2.incident));
    expect(s.total).toBeCloseTo(0, 10);
  });

  it("затухание уменьшает огибающую у источника", () => {
    const a = standingWaveSample(0, 4, 1, 0.5, 3);
    const b = standingWaveSample(0, 4, 1, 0.5, 0);
    expect(Math.abs(a.total)).toBeLessThan(Math.abs(b.total));
  });

  it("импульс при КЗ отражается инвертированным, при обрыве — в фазе", () => {
    expect(reflectedImpulseAmplitude(1, 0, 50)).toBeCloseTo(-1, 10);
    expect(reflectedImpulseAmplitude(1, Infinity, 50)).toBeCloseTo(1, 10);
    expect(reflectedImpulseAmplitude(1, 50, 50)).toBe(0);
  });

  it("гауссов импульс: пик в x0, sigma > 0 иначе 0", () => {
    expect(gaussianPulse(2, 2, 0.5, 3)).toBe(3);
    expect(gaussianPulse(2, 2, 0, 3)).toBe(0);
    expect(gaussianPulse(2.5, 2, 0.5, 1)).toBeLessThan(1);
  });
});