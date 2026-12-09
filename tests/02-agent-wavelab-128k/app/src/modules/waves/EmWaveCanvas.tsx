import { useRef } from "react";
import { useCanvasLoop, OSC_COLORS } from "../../canvas/useCanvasLoop";
import { drawLabel, fmtLength } from "../../canvas/draw";
import { emFieldB, emFieldE } from "../../physics/waves";

interface Props {
  freqHz: number;
  timeScale: number;
}

/**
 * Электромагнитная волна (антенна -> эфир): связанная поперечная волна
 * векторов E (вертикаль) и B (изометрическая ось) в 2.5D-проекции.
 * Поля связаны: E и B перпендикулярны и когерентны.
 */
export function EmWaveCanvas({ freqHz, timeScale }: Props) {
  const p = useRef({ freqHz, timeScale });
  p.current = { freqHz, timeScale };

  const canvasRef = useCanvasLoop((ctx, w, h, t) => {
    const { freqHz: f, timeScale: ts } = p.current;
    const tt = t * ts;
    const midY = h / 2 + 10;
    const lam = f > 0 ? 299792458 / f : 1;
    const lamPx = 130;
    const eAmpPx = h * 0.26;

    // Ось распространения
    ctx.strokeStyle = OSC_COLORS.axis;
    ctx.beginPath();
    ctx.moveTo(20, midY);
    ctx.lineTo(w - 14, midY);
    ctx.stroke();
    // стрелка скорости
    ctx.beginPath();
    ctx.moveTo(w - 14, midY);
    ctx.lineTo(w - 24, midY - 4);
    ctx.moveTo(w - 14, midY);
    ctx.lineTo(w - 24, midY + 4);
    ctx.stroke();
    drawLabel(ctx, "v = c", w - 52, midY - 10, OSC_COLORS.axis);

    // Антенна
    ctx.strokeStyle = OSC_COLORS.trace;
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(26, midY - 34);
    ctx.lineTo(26, midY + 34);
    ctx.stroke();
    ctx.lineWidth = 1;
    drawLabel(ctx, "антенна", 14, midY + 52, OSC_COLORS.text);

    const spanPx = Math.min(w - 80, lamPx * 3);
    const x0 = 40;
    const step = 7;

    for (let px = 0; px <= spanPx; px += step) {
      const yPhys = px * (lam / lamPx);
      const e = emFieldE(yPhys, tt, f, 1);
      const b = emFieldB(yPhys, tt, f, 1);
      const bx = x0 + px;

      // E — вертикальный вектор
      const eLen = e * eAmpPx;
      ctx.strokeStyle = "rgba(56, 217, 150, 0.85)";
      ctx.beginPath();
      ctx.moveTo(bx, midY);
      ctx.lineTo(bx, midY - eLen);
      ctx.stroke();

      // B — вектор в изометрической плоскости (направление 0.6; -0.5)
      const bScale = eAmpPx * 0.7;
      ctx.strokeStyle = "rgba(245, 184, 61, 0.85)";
      ctx.beginPath();
      ctx.moveTo(bx, midY);
      ctx.lineTo(bx + b * bScale * 0.6, midY + b * bScale * -0.5);
      ctx.stroke();
    }

    // Плавная кривая E
    ctx.strokeStyle = OSC_COLORS.trace;
    ctx.beginPath();
    for (let px = 0; px <= spanPx; px += 2) {
      const yPhys = px * (lam / lamPx);
      const e = emFieldE(yPhys, tt, f, 1) * eAmpPx;
      if (px === 0) ctx.moveTo(x0, midY - e);
      else ctx.lineTo(x0 + px, midY - e);
    }
    ctx.stroke();

    drawLabel(ctx, `λ = ${fmtLength(lam)}`, x0, 34, OSC_COLORS.traceSecondary);
  });

  return (
    <div className="canvas-box" style={{ height: 210 }}>
      <canvas ref={canvasRef} />
    </div>
  );
}