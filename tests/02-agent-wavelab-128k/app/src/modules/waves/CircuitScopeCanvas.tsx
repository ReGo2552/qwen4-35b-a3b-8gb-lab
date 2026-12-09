import { useRef } from "react";
import { useCanvasLoop, OSC_COLORS } from "../../canvas/useCanvasLoop";
import { drawGrid, drawLabel, drawMarkerLine, fmt, fmtTime } from "../../canvas/draw";

interface Props {
  freqHz: number;
  amplitudeV: number;
  resistanceOhm: number;
  timeScale: number;
}

/**
 * Живая осциллограмма цепи «микрофон -> кабель -> нагрузка»:
 * U(t), I(t) = U(t)/R, P(t) = U(t)^2/R (наглядно E ~ A^2).
 * Подсвечиваются период T и амплитуда.
 */
export function CircuitScopeCanvas({ freqHz, amplitudeV, resistanceOhm, timeScale }: Props) {
  const p = useRef({ freqHz, amplitudeV, resistanceOhm, timeScale });
  p.current = { freqHz, amplitudeV, resistanceOhm, timeScale };

  const canvasRef = useCanvasLoop((ctx, w, h, t) => {
    const { freqHz: f, amplitudeV: u0, resistanceOhm: r, timeScale: ts } = p.current;
    const midY = h / 2;
    const T = f > 0 ? 1 / f : 1;
    // Окно = 2.2 периода
    const windowSec = T * 2.2;
    const tt = t * ts;
    const t0 = tt - windowSec;

    drawGrid(ctx, w, h, { stepPx: Math.max(24, w / 40), originY: midY });

    const pxPerSec = w / windowSec;
    const uAmpPx = h * 0.3;
    const iMax = r > 0 ? u0 / r : 0;
    const pMax = r > 0 ? (u0 * u0) / r : 0;

    const plot = (fn: (tau: number) => number, scale: number, color: string) => {
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      let first = true;
      for (let px = 0; px <= w; px += 2) {
        const tau = t0 + px / pxPerSec;
        const v = fn(tau) * scale;
        if (!Number.isFinite(v)) {
          first = true;
          continue;
        }
        const y = midY - v;
        if (first) {
          ctx.moveTo(px, y);
          first = false;
        } else ctx.lineTo(px, y);
      }
      ctx.stroke();
    };

    const uOf = (tau: number) => u0 * Math.sin(2 * Math.PI * f * tau);

    plot(uOf, uAmpPx / Math.max(u0, 1e-9), OSC_COLORS.trace);
    // I(t) = U(t)/R нормирован на свой пик (75% высоты U) — все три кривые в пределах экрана
    plot((tau) => (iMax > 0 ? (uOf(tau) / u0) * uAmpPx * 0.75 : 0), 1, OSC_COLORS.traceSecondary);
    plot(
      (tau) => {
        const u = uOf(tau);
        return pMax > 0 ? (u * u) / r / pMax : 0;
      },
      uAmpPx,
      OSC_COLORS.traceTertiary,
    );

    // Маркеры: период T и амплитуда U
    const tMark = t0 + windowSec * 0.15;
    const xT = (tMark - t0) * pxPerSec;
    drawMarkerLine(ctx, xT, h, `t`, OSC_COLORS.axis);
    drawMarkerLine(ctx, xT + T * pxPerSec, h, `t + T (${fmtTime(T)})`, OSC_COLORS.marker);
    // двусторонняя стрелка периода
    ctx.strokeStyle = OSC_COLORS.marker;
    ctx.beginPath();
    ctx.moveTo(xT, h - 22);
    ctx.lineTo(xT + T * pxPerSec, h - 22);
    ctx.stroke();

    // Уровень амплитуды
    ctx.strokeStyle = "rgba(56, 217, 150, 0.5)";
    ctx.setLineDash([3, 4]);
    ctx.beginPath();
    ctx.moveTo(0, midY - uAmpPx);
    ctx.lineTo(w, midY - uAmpPx);
    ctx.stroke();
    ctx.setLineDash([]);
    drawLabel(ctx, `U = ${fmt(u0, 2)} В`, 6, midY - uAmpPx - 5, OSC_COLORS.trace);

    drawLabel(ctx, `I(t) = U/R · (${fmt(iMax * 1000, 1)} мА пик)`, 6, 16, OSC_COLORS.traceSecondary);
    drawLabel(ctx, `P(t) = U²/R · (${fmt(pMax * 1000, 1)} мВт пик)`, 6, 32, OSC_COLORS.traceTertiary);
  });

  return (
    <div className="canvas-box" style={{ height: 230 }}>
      <canvas ref={canvasRef} />
    </div>
  );
}