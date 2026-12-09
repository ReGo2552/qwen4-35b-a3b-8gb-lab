import { useRef } from "react";
import { useCanvasLoop, OSC_COLORS } from "../../canvas/useCanvasLoop";
import { drawGrid, drawLabel } from "../../canvas/draw";
import type { MicAnalyser } from "../../audio/audioEngine";

interface Props {
  mic: React.RefObject<MicAnalyser | null>;
}

/**
 * Живые осциллограмма речи и FFT-спектр с микрофона.
 * Данные берутся из AnalyserNode — никакой «декоративной» графики.
 */
export function MicCanvas({ mic }: Props) {
  const waveBuf = useRef(new Float32Array(2048));
  const freqBuf = useRef(new Float32Array(1024));

  const canvasRef = useCanvasLoop((ctx, w, h) => {
    const analyser = mic.current;
    const midY = h * 0.32;
    drawGrid(ctx, w, h, { stepPx: Math.max(28, w / 32), originY: midY });
    drawLabel(ctx, "Временная осциллограмма речи", 8, 16, OSC_COLORS.text);
    drawLabel(ctx, "FFT-спектр (частота -> уровень)", 8, midY + h * 0.22, OSC_COLORS.text);

    if (!analyser) {
      drawLabel(ctx, "микрофон выключен", w / 2 - 60, midY - 8, OSC_COLORS.text);
      return;
    }

    // Осциллограмма
    const wave = waveBuf.current;
    if (analyser.readTimeDomain(wave)) {
      ctx.strokeStyle = OSC_COLORS.trace;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      const n = wave.length;
      for (let i = 0; i < n; i += 2) {
        const x = (i / n) * w;
        const y = midY - wave[i]! * midY * 0.85;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
      ctx.lineWidth = 1;
    }

    // FFT: лог-частотная шкала 40 Гц .. 8 кГц
    const spec = freqBuf.current;
    if (analyser.readFrequencyDomain(spec)) {
      ctx.strokeStyle = OSC_COLORS.traceSecondary;
      ctx.beginPath();
      const topY = midY + 20;
      const specH = h - topY - 24;
      const fMin = 40;
      const fMax = 8000;
      for (let x = 0; x < w; x++) {
        const f = fMin * Math.pow(fMax / fMin, x / w);
        const bin = Math.min(spec.length - 1, Math.round((f * spec.length) / (analyser.binHz(1) * spec.length)));
        const db = spec[bin] ?? -100;
        const norm = Math.min(1, Math.max(0, (db + 100) / 80));
        const y = topY + specH * (1 - norm);
        if (x === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
      drawLabel(ctx, "40 Гц", 4, h - 8, OSC_COLORS.text);
      drawLabel(ctx, "8 кГц", w - 44, h - 8, OSC_COLORS.text);
    }
  });

  return (
    <div className="canvas-box" style={{ height: 240 }}>
      <canvas ref={canvasRef} />
    </div>
  );
}