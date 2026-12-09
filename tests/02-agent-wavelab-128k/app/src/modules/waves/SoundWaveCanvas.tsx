import { useRef } from "react";
import { useCanvasLoop } from "../../canvas/useCanvasLoop";
import { OSC_COLORS } from "../../canvas/useCanvasLoop";
import { drawLabel, fmtLength } from "../../canvas/draw";

interface Props {
  /** Частота звука, Гц. */
  freqHz: number;
  /** Множитель времени для замедления (реальная физика, масштаб времени). */
  timeScale: number;
}

const SOUND_SPEED = 343; // м/с, воздух

/**
 * Продольная волна: молекулы воздуха колеблются около положений
 * равновесия по синусоидному закону; сжатия/разрежения подсвечены
 * локальной плотностью (пропорциональна -ds/dx).
 */
export function SoundWaveCanvas({ freqHz, timeScale }: Props) {
  const scaleRef = useRef({ freqHz, timeScale });
  scaleRef.current = { freqHz, timeScale };

  const canvasRef = useCanvasLoop((ctx, w, h, t) => {
    const { freqHz: f, timeScale: ts } = scaleRef.current;
    const tt = t * ts;
    const lam = f > 0 ? SOUND_SPEED / f : 1;
    const ampPx = Math.min(26, h * 0.16);
    const midY = h / 2;

    // Физическое окно экрана за clamp [0.5 м .. 10 м]: с ростом частоты
    // длина волны сокращается, и сгущения на экране становятся чаще.
    const xStart = 30;
    const spanPx = Math.max(120, w - 60);
    const windowM = Math.min(10, Math.max(0.5, lam * 4.2));
    const pxPerM = spanPx / windowM;

    // Спикер слева
    ctx.fillStyle = "#22314a";
    ctx.fillRect(xStart - 22, midY - h * 0.22, 14, h * 0.44);
    ctx.fillStyle = OSC_COLORS.text;
    drawLabel(ctx, "источник", xStart - 26, midY + h * 0.3);

    const count = Math.max(40, Math.round(spanPx / 4));
    for (let i = 0; i <= count; i++) {
      const baseX = xStart + (i / count) * spanPx;
      const xM = ((baseX - xStart) / pxPerM);
      // смещение частицы: s = A*sin(k*x - w*t)
      const k = (2 * Math.PI) / lam;
      const wAng = 2 * Math.PI * f;
      const s = Math.sin(k * xM - wAng * tt);
      const dx = s * ampPx;
      // плотность ~ -ds/dx = -A*k*cos(...)
      const density = -Math.cos(k * xM - wAng * tt);
      const alpha = 0.35 + 0.6 * Math.max(0, density);
      ctx.beginPath();
      ctx.arc(baseX + dx, midY, 2.6, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(111, 168, 255, ${alpha.toFixed(3)})`;
      ctx.fill();
    }

    // Огибающая смещения
    ctx.strokeStyle = "rgba(56, 217, 150, 0.45)";
    ctx.beginPath();
    for (let px = 0; px <= spanPx; px += 2) {
      const xM = px / pxPerM;
      const k = (2 * Math.PI) / lam;
      const s = Math.sin(k * xM - 2 * Math.PI * f * tt) * ampPx;
      const y = midY + s * 2.2;
      if (px === 0) ctx.moveTo(xStart + px, y);
      else ctx.lineTo(xStart + px, y);
    }
    ctx.stroke();

    drawLabel(ctx, `продольная волна: λ = ${fmtLength(lam)}`, xStart, h - 12, OSC_COLORS.text);
    drawLabel(ctx, "перенос энергии — без переноса вещества", xStart, 18, OSC_COLORS.trace);
  });

  return (
    <div className="canvas-box" style={{ height: 190 }}>
      <canvas ref={canvasRef} />
    </div>
  );
}