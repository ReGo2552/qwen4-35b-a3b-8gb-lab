import { useRef } from "react";
import { useCanvasLoop, OSC_COLORS } from "../../canvas/useCanvasLoop";
import { drawLabel } from "../../canvas/draw";
import { constellationPoints, decideSymbols, type ModulationKind } from "../../physics/modulation";

interface Props {
  rxI: number[];
  rxQ: number[];
  txSymbols: number[];
  kind: ModulationKind;
}

/**
 * Сигнальное созвездие (I/Q Constellation): идеальные точки,
 * шумовые облака принятых символов и решения детектора.
 * Ошибочные решения подсвечены красным.
 */
export function ConstellationCanvas({ rxI, rxQ, txSymbols, kind }: Props) {
  const data = useRef({ rxI, rxQ, txSymbols, kind });
  data.current = { rxI, rxQ, txSymbols, kind };

  const canvasRef = useCanvasLoop((ctx, w, h) => {
    const { rxI: ii, rxQ: qq, txSymbols: tx, kind: k } = data.current;
    const cx = w / 2;
    const cy = h / 2;
    const scale = Math.min(w, h) * 0.36;

    // Оси
    ctx.strokeStyle = OSC_COLORS.axis;
    ctx.beginPath();
    ctx.moveTo(cx - scale * 1.35, cy);
    ctx.lineTo(cx + scale * 1.35, cy);
    ctx.moveTo(cx, cy - scale * 1.35);
    ctx.lineTo(cx, cy + scale * 1.35);
    ctx.stroke();
    drawLabel(ctx, "I", cx + scale * 1.35 - 12, cy - 6, OSC_COLORS.text);
    drawLabel(ctx, "Q", cx + 8, cy - scale * 1.35 + 12, OSC_COLORS.text);

    // Созвездие-эталон
    const pts = constellationPoints(k);
    for (const p of pts) {
      ctx.beginPath();
      ctx.arc(cx + p.i * scale, cy - p.q * scale, 4, 0, Math.PI * 2);
      ctx.strokeStyle = OSC_COLORS.marker;
      ctx.stroke();
    }

    // Принятые точки: зелёные — верное решение, красные — ошибка
    const decisions = decideSymbols(k, ii, qq);
    const maxPts = 600;
    for (let n = 0; n < Math.min(ii.length, maxPts); n++) {
      const x = cx + ii[n]! * scale * 0.98;
      const y = cy - qq[n]! * scale * 0.98;
      const wrong = tx[n] !== decisions[n];
      ctx.beginPath();
      ctx.arc(x, y, 2.2, 0, Math.PI * 2);
      ctx.fillStyle = wrong ? "rgba(226, 96, 108, 0.85)" : "rgba(56, 217, 150, 0.45)";
      ctx.fill();
    }

    drawLabel(ctx, `${k.toUpperCase()} · ${Math.min(ii.length, maxPts)} принятых символов`, 8, 16, OSC_COLORS.text);
  });

  return (
    <div className="canvas-box" style={{ height: 320 }}>
      <canvas ref={canvasRef} />
    </div>
  );
}