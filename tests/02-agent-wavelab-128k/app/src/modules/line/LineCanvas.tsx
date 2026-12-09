import { useRef } from "react";
import { useCanvasLoop, OSC_COLORS } from "../../canvas/useCanvasLoop";
import { drawLabel } from "../../canvas/draw";
import {
  reflectionCoefficient,
  travelingWaveAt,
  gaussianPulse,
  reflectedImpulseAmplitude,
} from "../../physics/transmissionLine";

export type LineMode = "sine" | "pulse";

interface Props {
  z0Ohm: number;
  zLoadOhm: number;
  attenuationDb: number;
  mode: LineMode;
  showIncident: boolean;
  showReflected: boolean;
  showTotal: boolean;
  timeScale: number;
}

/** Модельная длина линии: 2 длины волны на экран. */
const LINE_LENGTH_M = 4;
const LINE_LAMBDA_M = 2;

/**
 * Анимация линии передачи:
 * - синусоида: падающая, отражённая и суммарная (стоячая) волны;
 * - импульс: гауссов импульс бежит к нагрузке и отражается с коэффициентом Γ.
 * Все формы считаются физикой travelingWaveAt / gaussianPulse.
 */
export function LineCanvas(props: Props) {
  const p = useRef(props);
  p.current = props;

  const canvasRef = useCanvasLoop((ctx, w, h, t) => {
    const {
      z0Ohm, zLoadOhm, attenuationDb, mode,
      showIncident, showReflected, showTotal, timeScale,
    } = p.current;

    const midY = h / 2;
    const amp = h * 0.3;
    const x0 = 46;
    const x1 = w - 46;
    const span = x1 - x0;

    // Кабель
    ctx.strokeStyle = "#2c415f";
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.moveTo(x0, midY + amp + 26);
    ctx.lineTo(x1, midY + amp + 26);
    ctx.stroke();
    ctx.lineWidth = 1;

    // Источник и нагрузка
    ctx.fillStyle = "#22314a";
    ctx.fillRect(x0 - 30, midY - 24, 26, 48);
    ctx.fillStyle = zLoadOhm === 0 ? "#e2606c" : "#38d996";
    ctx.fillRect(x1 + 4, midY - 24, 10, 48);
    drawLabel(ctx, "источник", x0 - 34, midY + 40, OSC_COLORS.text);
    const loadLabel = zLoadOhm === 0 ? "КЗ 0 Ом" : !Number.isFinite(zLoadOhm) ? "обрыв" : `нагрузка ${zLoadOhm} Ом`;
    ctx.font = "12px ui-monospace, 'Cascadia Mono', 'JetBrains Mono', Consolas, monospace";
    const loadLabelW = ctx.measureText(loadLabel).width;
    drawLabel(ctx, loadLabel, Math.min(x1 - 30, w - loadLabelW - 8), midY + 40, OSC_COLORS.text);
    drawLabel(ctx, `Z₀ = ${z0Ohm} Ом`, x0 + 4, midY + amp + 48, OSC_COLORS.text);

    if (mode === "sine") {
      // λ в пикселях: 2 длины волны на экран
      const gamma = reflectionCoefficient(zLoadOhm, z0Ohm);
      const phase = t * timeScale * 6;
      const trace = (which: "incident" | "reflected" | "total", color: string, on: boolean) => {
        if (!on) return;
        ctx.strokeStyle = color;
        ctx.beginPath();
        let first = true;
        for (let px = 0; px <= span; px += 2) {
          const xM = (px / span) * LINE_LENGTH_M;
          const s = travelingWaveAt(xM, LINE_LENGTH_M, LINE_LAMBDA_M, gamma, attenuationDb, phase);
          const v = which === "incident" ? s.incident : which === "reflected" ? s.reflected : s.total;
          const y = midY - v * amp;
          if (!Number.isFinite(y)) { first = true; continue; }
          if (first) { ctx.moveTo(x0 + px, y); first = false; }
          else ctx.lineTo(x0 + px, y);
        }
        ctx.stroke();
      };
      trace("total", OSC_COLORS.trace, showTotal);
      trace("incident", OSC_COLORS.traceSecondary, showIncident);
      trace("reflected", OSC_COLORS.traceTertiary, showReflected);
      drawLabel(ctx, "стоячая волна: суперпозиция падающей и отражённой", x0, 16, OSC_COLORS.trace);
      return;
    }

    // Импульсный режим
    const sigma = span / 14;
    const vPx = span / 2.4; // скорость в px/с
    const cycle = 3.2; // период повтора, с
    const tc = (t * timeScale * 4) % cycle;
    const headX = Math.min(tc * vPx, span * 1.4);

    const pulseAt = (px: number): number => {
      if (headX <= span) {
        return gaussianPulse(px, headX, sigma, 1);
      }
      // импульс отразился: центр едет назад от нагрузки, амплитуда × Γ
      const center = 2 * span - headX;
      return reflectedImpulseAmplitude(1, zLoadOhm, z0Ohm) * gaussianPulse(px, center, sigma, 1);
    };

    ctx.strokeStyle = OSC_COLORS.trace;
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    let first = true;
    for (let px = 0; px <= span; px += 2) {
      const env = Math.exp((-attenuationDb / 20) * Math.LN10 * (px / span));
      const y = midY - pulseAt(px) * amp * env;
      if (first) { ctx.moveTo(x0 + px, y); first = false; }
      else ctx.lineTo(x0 + px, y);
    }
    ctx.stroke();
    ctx.lineWidth = 1;

    const reflAmp = reflectedImpulseAmplitude(1, zLoadOhm, z0Ohm);
    drawLabel(
      ctx,
      `амплитуда отражения Γ = ${Number.isFinite(reflAmp) ? reflAmp.toFixed(2) : "—"} ${reflAmp < 0 ? "(инверсия на КЗ)" : reflAmp > 0 ? "(в фазе на обрыве)" : ""}`,
      x0, 16, OSC_COLORS.trace,
    );
  });

  return (
    <div className="canvas-box" style={{ height: 280 }}>
      <canvas ref={canvasRef} />
    </div>
  );
}