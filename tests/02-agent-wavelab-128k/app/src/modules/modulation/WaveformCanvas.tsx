import { useRef } from "react";
import { useCanvasLoop, OSC_COLORS } from "../../canvas/useCanvasLoop";
import { drawGrid, drawLabel } from "../../canvas/draw";

interface Props {
  rxI: number[];
  rxQ: number[];
}

/**
 * Временная осциллограмма принятого сигнала:
 * s(t) = I·cos(ωt) − Q·sin(ωt) внутри каждого символового интервала,
 * шум — аддитивная составляющая, уже входящая в отсчёты I/Q.
 */
export function WaveformCanvas({ rxI, rxQ }: Props) {
  const data = useRef({ rxI, rxQ });
  data.current = { rxI, rxQ };

  const canvasRef = useCanvasLoop((ctx, w, h) => {
    const { rxI: ii, rxQ: qq } = data.current;
    const midY = h / 2;
    drawGrid(ctx, w, h, { stepPx: Math.max(26, w / 36), originY: midY });
    if (ii.length === 0) return;

    const n = Math.min(ii.length, 24);
    const symW = w / n;
    const amp = h * 0.34;
    // Носитель: 2.5 полных периода на символ — только для наглядности огибающей
    const cycPerSym = 2.5;

    // Огибающая принятого сигнала
    ctx.strokeStyle = OSC_COLORS.trace;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    for (let s = 0; s < n; s++) {
      const I = ii[s] ?? 0;
      const Q = qq[s] ?? 0;
      const steps = 48;
      for (let k = 0; k <= steps; k++) {
        const frac = k / steps;
        const t = s + frac;
        const env = I * Math.cos(2 * Math.PI * cycPerSym * frac) - Q * Math.sin(2 * Math.PI * cycPerSym * frac);
        const x = t * symW;
        const y = midY - env * amp;
        if (s === 0 && k === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
    }
    ctx.stroke();
    ctx.lineWidth = 1;

    // Маркеры границ символов
    for (let s = 0; s <= n; s++) {
      ctx.strokeStyle = "rgba(77, 106, 143, 0.5)";
      ctx.beginPath();
      ctx.moveTo(s * symW, 8);
      ctx.lineTo(s * symW, h - 8);
      ctx.stroke();
    }
    drawLabel(ctx, "принятый сигнал I·cos − Q·sin (24 символа)", 8, 16, OSC_COLORS.trace);
  });

  return (
    <div className="canvas-box" style={{ height: 220 }}>
      <canvas ref={canvasRef} />
    </div>
  );
}