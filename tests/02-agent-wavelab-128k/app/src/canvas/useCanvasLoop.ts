import { useEffect, useRef, type RefObject } from "react";

export type DrawFn = (
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  timeSec: number,
) => void;

/**
 * HiDPI-canvas с ResizeObserver и rAF-циклом 60 FPS.
 * Возвращает ref на canvas; draw вызывается каждый кадр в CSS-пикселях.
 * При размонтировании — cancelAnimationFrame и disconnect наблюдателя.
 */
export function useCanvasLoop(draw: DrawFn): RefObject<HTMLCanvasElement | null> {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const drawRef = useRef<DrawFn>(draw);
  drawRef.current = draw;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let rafId = 0;
    let cssW = 0;
    let cssH = 0;
    const start = performance.now();

    const applySize = () => {
      const dpr = window.devicePixelRatio || 1;
      const rect = canvas.getBoundingClientRect();
      cssW = Math.max(1, Math.round(rect.width));
      cssH = Math.max(1, Math.round(rect.height));
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
    };

    applySize();
    const observer = new ResizeObserver(() => applySize());
    observer.observe(canvas);

    const frame = (now: number) => {
      const dpr = window.devicePixelRatio || 1;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, cssW, cssH);
      drawRef.current(ctx, cssW, cssH, (now - start) / 1000);
      rafId = requestAnimationFrame(frame);
    };
    rafId = requestAnimationFrame(frame);

    return () => {
      cancelAnimationFrame(rafId);
      observer.disconnect();
    };
  }, []);

  return canvasRef;
}

/** Цвета палитры осциллографа, доступные и скриптам, и компонентам. */
export const OSC_COLORS = {
  bg: "#0b1220",
  grid: "#1c2a3f",
  gridMajor: "#2c415f",
  axis: "#4d6a8f",
  trace: "#38d996",
  traceSecondary: "#f5b83d",
  traceTertiary: "#e2606c",
  marker: "#6fa8ff",
  text: "#8fa3bf",
} as const;