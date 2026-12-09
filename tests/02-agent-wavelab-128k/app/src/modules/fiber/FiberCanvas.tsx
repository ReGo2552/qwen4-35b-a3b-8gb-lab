import { useRef } from "react";
import { useCanvasLoop, OSC_COLORS } from "../../canvas/useCanvasLoop";
import { drawLabel } from "../../canvas/draw";
import { traceCoreRay } from "../../physics/fiber";

interface Props {
  /** Угол ввода луча к оси волокна, градусы. */
  angleDeg: number;
  n1: number;
  n2: number;
  criticalAngleFromAxisRad: number;
}

const CORE_HALF = 26; // полуширина сердцевины, px

/**
 * Разрез оптического волокна с трассировкой луча:
 * при выполнении условия TIR — зигзаг отражений, иначе луч
 * преломляется и уходит в оболочку (явная индикация потери).
 */
export function FiberCanvas({ angleDeg, n1, n2, criticalAngleFromAxisRad }: Props) {
  const p = useRef({ angleDeg, n1, n2, criticalAngleFromAxisRad });
  p.current = { angleDeg, n1, n2, criticalAngleFromAxisRad };

  const canvasRef = useCanvasLoop((ctx, w, h) => {
    const { angleDeg: aDeg, n1: nn1, n2: nn2, criticalAngleFromAxisRad: critAxis } = p.current;
    const midY = h / 2;
    const xIn = 60;
    const xOut = w - 40;
    const coreTop = midY - CORE_HALF;
    const coreBot = midY + CORE_HALF;

    // Оболочка и сердцевина
    ctx.fillStyle = "#152238";
    ctx.fillRect(0, coreTop - 60, w, 60);
    ctx.fillRect(0, coreBot, w, 60);
    ctx.fillStyle = "#1d3a52";
    ctx.fillRect(0, coreTop, w, CORE_HALF * 2);
    ctx.strokeStyle = "#3d627f";
    ctx.strokeRect(-2, coreTop, w + 4, CORE_HALF * 2);

    drawLabel(ctx, `оболочка n₂ = ${nn2.toFixed(3)}`, 10, coreTop - 44, OSC_COLORS.text);
    drawLabel(ctx, `сердцевина n₁ = ${nn1.toFixed(3)}`, 10, coreTop + 16, OSC_COLORS.trace);

    if (nn1 <= nn2) {
      drawLabel(ctx, "n₁ ≤ n₂: полное внутреннее отражение невозможно", w / 2 - 165, midY + 16, OSC_COLORS.traceTertiary);
      return;
    }

    const angleRad = (aDeg * Math.PI) / 180;
    const trace = traceCoreRay(CORE_HALF, xOut - xIn, angleRad, critAxis);
    const color = trace.leaked ? OSC_COLORS.traceTertiary : OSC_COLORS.trace;

    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    for (const seg of trace.segments) {
      ctx.beginPath();
      ctx.moveTo(xIn + seg.x1, midY + seg.y1);
      ctx.lineTo(xIn + seg.x2, midY + seg.y2);
      ctx.stroke();
    }
    ctx.lineWidth = 1;

    if (trace.leaked) {
      // На границе луч преломляется в оболочку по закону Снеллиуса:
      // n1·sin θi = n2·sin θt (θ от нормали); здесь θi < θc, решение есть.
      const last = trace.segments[trace.segments.length - 1];
      if (last) {
        const dirX = Math.sign(last.x2 - last.x1) || 1;
        const dirY = Math.sign(last.y2) || 1;
        const thetaI = Math.PI / 2 - angleRad;
        const sinT = (nn1 / nn2) * Math.sin(thetaI);
        const thetaT = Math.abs(sinT) <= 1 ? Math.asin(sinT) : Math.PI / 2;
        const axisAngle = Math.PI / 2 - thetaT; // угол преломлённого луча к оси
        ctx.strokeStyle = "rgba(226, 96, 108, 0.55)";
        ctx.setLineDash([6, 5]);
        ctx.beginPath();
        ctx.moveTo(xIn + last.x2, midY + last.y2);
        ctx.lineTo(
          xIn + last.x2 + Math.cos(axisAngle) * dirX * 130,
          midY + last.y2 + dirY * Math.sin(axisAngle) * 130,
        );
        ctx.stroke();
        ctx.setLineDash([]);
        drawLabel(ctx, "угол ввода больше критического — луч преломляется и уходит в оболочку (потеря)", xIn + 20, h - 14, OSC_COLORS.traceTertiary);
      }
    } else {
      drawLabel(ctx, "полное внутреннее отражение: свет ведёт по сердцевине", xIn + 40, h - 14, OSC_COLORS.trace);
    }

    // Нормаль и угол ввода во входе
    ctx.strokeStyle = OSC_COLORS.axis;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(xIn, coreTop - 50);
    ctx.lineTo(xIn, coreBot + 50);
    ctx.stroke();
    ctx.setLineDash([]);
    drawLabel(ctx, "вход · нормаль", xIn - 20, coreTop - 56, OSC_COLORS.text);
    drawLabel(
      ctx,
      `угол ввода к оси: ${aDeg.toFixed(1)}° · критический (от оси): ${((critAxis * 180) / Math.PI).toFixed(1)}°`,
      xIn + 90,
      coreTop - 12,
      OSC_COLORS.marker,
    );
  });

  return (
    <div className="canvas-box" style={{ height: 260 }}>
      <canvas ref={canvasRef} />
    </div>
  );
}