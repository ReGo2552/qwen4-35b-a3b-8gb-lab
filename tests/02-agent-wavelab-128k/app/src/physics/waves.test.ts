import { describe, it, expect } from "vitest";
import {
  C_LIGHT,
  MEDIA,
  period,
  wavelength,
  voltageAt,
  currentAt,
  powerAt,
  soundParticleDisplacement,
  halfWaveAntenna,
  dbmToMilliwatt,
  milliwattToDbm,
} from "./waves";

describe("волновые величины", () => {
  it("звук 300 Гц в воздухе: lambda ≈ 1.143 м", () => {
    const lam = wavelength(300, 343);
    expect(lam).toBeCloseTo(1.143, 2);
  });

  it("период: T = 1/f", () => {
    expect(period(50)).toBeCloseTo(0.02, 12);
    expect(period(0)).toBe(Infinity);
    expect(period(-10)).toBe(Infinity);
  });

  it("FM 100 МГц в вакууме: lambda ≈ 3.0 м", () => {
    expect(wavelength(100e6, C_LIGHT)).toBeCloseTo(3.0, 1);
  });

  it("Wi-Fi 2.4 ГГц: lambda ≈ 12.5 см", () => {
    expect(wavelength(2.4e9, C_LIGHT)).toBeCloseTo(0.125, 2);
  });

  it("кабель: v = 0.66c", () => {
    expect(MEDIA.cable.speed).toBeCloseTo(0.66 * C_LIGHT, 0);
  });

  it("нулевая/отрицательная частота не даёт мусора", () => {
    expect(wavelength(0, 343)).toBeNaN();
    expect(wavelength(-5, 343)).toBeNaN();
  });
});

describe("цепь U-I-P", () => {
  it("I = U/R, P = U^2/R (E ~ A^2)", () => {
    const u = voltageAt(0.005, 50, 10);
    expect(u).toBeCloseTo(10 * Math.sin(2 * Math.PI * 50 * 0.005), 12);
    expect(currentAt(u, 100)).toBeCloseTo(u / 100, 12);
    expect(powerAt(u, 100)).toBeCloseTo((u * u) / 100, 12);
  });

  it("P удваивается при удвоении амплитуды", () => {
    const p1 = powerAt(voltageAt(0.001, 60, 5), 50);
    const p2 = powerAt(voltageAt(0.001, 60, 10), 50);
    expect(p2 / p1).toBeCloseTo(4, 10);
  });

  it("R = 0 не вызывает деления на ноль", () => {
    expect(currentAt(5, 0)).toBe(0);
    expect(powerAt(5, 0)).toBe(0);
  });
});

describe("звук и антенны", () => {
  it("смещение частицы ограничено амплитудой", () => {
    for (let t = 0; t < 0.01; t += 0.001) {
      const s = soundParticleDisplacement(0.5, t, 300, 0.001);
      expect(Math.abs(s)).toBeLessThanOrEqual(0.001 + 1e-12);
    }
  });

  it("полуволновая антенна 100 МГц ≈ 1.499 м", () => {
    expect(halfWaveAntenna(100e6, C_LIGHT)).toBeCloseTo(1.499, 3);
  });
});

describe("дБм <-> мВт", () => {
  it("roundtrip и опорные точки", () => {
    expect(dbmToMilliwatt(0)).toBeCloseTo(1, 10);
    expect(dbmToMilliwatt(30)).toBeCloseTo(1000, 6);
    expect(milliwattToDbm(1)).toBeCloseTo(0, 10);
    expect(milliwattToDbm(1000)).toBeCloseTo(30, 8);
    expect(milliwattToDbm(0)).toBe(-Infinity);
    expect(milliwattToDbm(-5)).toBe(-Infinity);
    expect(milliwattToDbm(dbmToMilliwatt(17.5))).toBeCloseTo(17.5, 8);
  });
});