import { useRef } from "react";
import { useCanvasLoop, OSC_COLORS } from "../../canvas/useCanvasLoop";
import { drawGrid, drawLabel } from "../../canvas/draw";

interface Props {
  /** Входная сигма импульса, отн. ед. */
  sigmaIn: number;
  /** Выходная сигма после дисперсии. */
  sigmaOut: number;
  /** Относительная амплитуда после затухания, 0..1. */
  amplitudeFraction: number;
}

/**
 * Форма входного и выходного оптического импульса:
 *gauss-импульс A·exp(−(t−t₀)²/(2σ²)) с реальным уширением
 * σ_out = √(σ_in² + (D·L)²) и затуханием 10^(−L/10).
 */
export function PulseCanvas({ sigmaIn, sigmaOut, amplitudeFraction }: Props) {
  const p = useRef({ sigmaIn, sigmaOut, amplitudeFraction });
  p.current = { sigmaIn, sigmaOut, amplitudeFraction };

  const canvasRef = useCanvasLoop((ctx, w, h) => {
    const { sigmaIn: si, sigmaOut: so, amplitudeFraction: af } = p.current;
    const midY = h - 34;
    drawGrid(ctx, w, h, { stepPx: Math.max(30, w / 30), originY: midY });

    const t0 = w * 0.38;
    const tScale = w / 12; // 12 σ_in по ширине экрана
    const amp = (h - 60) * 0.8;

    const gauss = (t: number, sigma: number, a: number) => {
      if (!(sigma > 0)) return 0;
      const d = (t - t0) / tScale;
      return a * Math.exp(-(d * d) / (2 * sigma * sigma));
    };

    // Вход (пунктир)
    ctx.strokeStyle = OSC_COLORS.traceSecondary;
    ctx.setLineDash([6, 5]);
    ctx.beginPath();
    for (let px = 0; px <= w; px += 2) {
      const y = midY - gauss(px, si, amp * 0.92);
      if (px === 0) ctx.moveTo(px, y);
      else ctx.lineTo(px, y);
    }
    ctx.stroke();
    ctx.setLineDash([]);

    // Выход (сплошной): уширение + затухание
    ctx.strokeStyle = OSC_COLORS.trace;
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    for (let px = 0; px <= w; px += 2) {
      const y = midY - gauss(px, so, amp * 0.92 * af);
      if (px === 0) ctx.moveTo(px, y);
      else ctx.lineTo(px, y);
    }
    ctx.stroke();
    ctx.lineWidth = 1;

    drawLabel(ctx, "входной импульс", 8, 16, OSC_COLORS.traceSecondary);
    drawLabel(ctx, "выходной импульс", 8, 32, OSC_COLORS.trace);
    drawLabel(
      ctx,
      `σ: ${si.toFixed(2)} → ${so.toFixed(2)} · амплитуда ${(af * 100).toFixed(1)}%`,
      8,
      midY + 18,
      OSC_COLORS.text,
    );
  });

  return (
    <div className="canvas-box" style={{ height: 220 }}>
      <canvas ref={canvasRef} />
    </div>
  );
}