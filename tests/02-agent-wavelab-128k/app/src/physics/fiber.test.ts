import { describe, it, expect } from "vitest";
import {
  snellRefractedAngle,
  criticalAngleRad,
  numericalAperture,
  acceptanceAngleRad,
  FIBER_WINDOWS,
  fiberAttenuationDb,
  fiberOutputPowerFraction,
  pulseBroadening,
  traceCoreRay,
} from "./fiber";

describe("преломление и полное внутреннее отражение", () => {
  it("n1=1.48, n2=1.46: критический угол ≈ 80.56°, NA ≈ 0.2425", () => {
    const tc = criticalAngleRad(1.48, 1.46);
    expect((tc * 180) / Math.PI).toBeCloseTo(80.56, 1);
    expect(numericalAperture(1.48, 1.46)).toBeCloseTo(0.2425, 3);
  });

  it("n1 <= n2: критического угла нет (NaN), NA = 0", () => {
    expect(Number.isNaN(criticalAngleRad(1.46, 1.48))).toBe(true);
    expect(Number.isNaN(criticalAngleRad(1.5, 1.5))).toBe(true);
    expect(numericalAperture(1.46, 1.48)).toBe(0);
    expect(numericalAperture(-1, 1)).toBe(0);
  });

  it("угол приёма: arcsin(NA)", () => {
    const acc = acceptanceAngleRad(1.48, 1.46);
    expect((acc * 180) / Math.PI).toBeCloseTo((Math.asin(0.2425) * 180) / Math.PI, 2);
    expect(acceptanceAngleRad(2, 1)).toBeCloseTo(Math.PI / 2, 6);
  });

  it("Снеллиус: меньше критического — преломление, больше — NaN (TIR)", () => {
    const tc = criticalAngleRad(1.48, 1.46);
    const t2 = snellRefractedAngle(tc - 0.05, 1.48, 1.46);
    expect(Number.isFinite(t2)).toBe(true);
    const tir = snellRefractedAngle(tc + 0.05, 1.48, 1.46);
    expect(Number.isNaN(tir)).toBe(true);
  });

  it("нулевой угол: t2 = 0", () => {
    expect(snellRefractedAngle(0, 1.48, 1.46)).toBe(0);
  });
});

describe("затухание и дисперсия", () => {
  it("окна: 850/1310/1550 нм заданы", () => {
    expect(FIBER_WINDOWS.map((w) => w.wavelengthNm)).toEqual([850, 1310, 1550]);
    expect(FIBER_WINDOWS[2]!.attenuationDbPerKm).toBeCloseTo(0.2, 6);
  });

  it("затухание линейно по длине", () => {
    expect(fiberAttenuationDb(0.35, 10)).toBeCloseTo(3.5, 10);
    expect(fiberAttenuationDb(0.35, 0)).toBe(0);
    expect(fiberOutputPowerFraction(3)).toBeCloseTo(0.501, 2);
    expect(fiberOutputPowerFraction(10)).toBeCloseTo(0.1, 6);
  });

  it("уширение импульса: L=0 -> sigma_in; растёт с длиной", () => {
    expect(pulseBroadening(1, 2, 0)).toBeCloseTo(1, 10);
    expect(pulseBroadening(1, 2, 5)).toBeCloseTo(Math.sqrt(1 + 100), 10);
    expect(pulseBroadening(0, 2, 5)).toBeNaN();
  });
});

describe("трассировка луча", () => {
  it("малый угол к оси (guiding): зигзаг с отражениями", () => {
    // критический угол от оси: pi/2 - 80.56° ≈ 9.44°
    const critFromAxis = Math.PI / 2 - criticalAngleRad(1.48, 1.46);
    const { segments, leaked } = traceCoreRay(25, 2000, critFromAxis / 2, critFromAxis);
    expect(leaked).toBe(false);
    expect(segments.length).toBeGreaterThan(3);
  });

  it("сегменты зигзага не выходят за стенки сердцевины", () => {
    const critFromAxis = Math.PI / 2 - criticalAngleRad(1.48, 1.46);
    for (const angleDeg of [1, 3, 5, 8]) {
      const { segments, leaked } = traceCoreRay(
        26,
        900,
        (angleDeg * Math.PI) / 180,
        critFromAxis,
      );
      expect(leaked).toBe(false);
      for (const seg of segments) {
        expect(Math.abs(seg.y1)).toBeLessThanOrEqual(26 + 1e-9);
        expect(Math.abs(seg.y2)).toBeLessThanOrEqual(26 + 1e-9);
      }
      // смежные сегменты соединены: конец предыдущего = начало следующего
      for (let n = 1; n < segments.length; n++) {
        expect(segments[n]!.x1).toBeCloseTo(segments[n - 1]!.x2, 9);
        expect(segments[n]!.y1).toBeCloseTo(segments[n - 1]!.y2, 9);
      }
    }
  });

  it("большой угол: луч уходит в оболочку", () => {
    const critFromAxis = Math.PI / 2 - criticalAngleRad(1.48, 1.46);
    const { leaked } = traceCoreRay(25, 500, critFromAxis * 1.5, critFromAxis);
    expect(leaked).toBe(true);
  });

  it("нулевой угол: луч идёт по оси без отражений", () => {
    const { segments, leaked } = traceCoreRay(25, 500, 0, 0.16);
    expect(leaked).toBe(false);
    expect(segments).toHaveLength(1);
    expect(segments[0]!.y2).toBe(0);
  });

  it("нулевая геометрия не ломает трассировку", () => {
    const r = traceCoreRay(0, 500, 0.05, 0.16);
    expect(r.segments).toHaveLength(0);
  });
});