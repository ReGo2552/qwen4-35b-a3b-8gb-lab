import { OSC_COLORS } from "./useCanvasLoop";

export interface GridOptions {
  /** Шаг сетки по X в CSS-пикселях. */
  stepPx: number;
  originX?: number;
  originY?: number;
}

/** Сетка осциллографа + нулевые оси. */
export function drawGrid(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  opts: GridOptions,
): void {
  const { stepPx, originX = 0, originY = Math.round(h / 2) } = opts;
  if (!(stepPx > 4)) return;

  ctx.lineWidth = 1;
  ctx.strokeStyle = OSC_COLORS.grid;
  ctx.beginPath();
  for (let x = originX % stepPx; x <= w; x += stepPx) {
    ctx.moveTo(Math.round(x) + 0.5, 0);
    ctx.lineTo(Math.round(x) + 0.5, h);
  }
  for (let y = originY % stepPx; y <= h; y += stepPx) {
    ctx.moveTo(0, Math.round(y) + 0.5);
    ctx.lineTo(w, Math.round(y) + 0.5);
  }
  ctx.stroke();

  ctx.strokeStyle = OSC_COLORS.gridMajor;
  ctx.beginPath();
  const major = stepPx * 5;
  for (let x = originX % major; x <= w; x += major) {
    ctx.moveTo(Math.round(x) + 0.5, 0);
    ctx.lineTo(Math.round(x) + 0.5, h);
  }
  for (let y = originY % major; y <= h; y += major) {
    ctx.moveTo(0, Math.round(y) + 0.5);
    ctx.lineTo(w, Math.round(y) + 0.5);
  }
  ctx.stroke();

  ctx.strokeStyle = OSC_COLORS.axis;
  ctx.beginPath();
  ctx.moveTo(0, Math.round(originY) + 0.5);
  ctx.lineTo(w, Math.round(originY) + 0.5);
  ctx.stroke();
}

/** Подпись значения у оси. */
export function drawLabel(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  color: string = OSC_COLORS.text,
): void {
  ctx.font = "12px ui-monospace, 'Cascadia Mono', 'JetBrains Mono', Consolas, monospace";
  ctx.fillStyle = color;
  ctx.fillText(text, x, y);
}

/** Вертикальная выносная линия с подписью (период, длина волны). */
export function drawMarkerLine(
  ctx: CanvasRenderingContext2D,
  x: number,
  h: number,
  label: string,
  color: string,
): void {
  ctx.strokeStyle = color;
  ctx.setLineDash([5, 4]);
  ctx.beginPath();
  ctx.moveTo(Math.round(x) + 0.5, 0);
  ctx.lineTo(Math.round(x) + 0.5, h);
  ctx.stroke();
  ctx.setLineDash([]);
  drawLabel(ctx, label, x + 4, 14, color);
}

/** Формат числа для телеметрии: без мусора Infinity/NaN. */
export function fmt(value: number, digits = 2, unit = ""): string {
  if (!Number.isFinite(value)) {
    if (value === Infinity) return `∞${unit}`;
    if (value === -Infinity) return `−∞${unit}`;
    return "—";
  }
  const s = value.toLocaleString("ru-RU", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return unit ? `${s} ${unit}` : s;
}

/** Научный формат для BER и малых величин. */
export function fmtSci(value: number, digits = 2): string {
  if (!Number.isFinite(value)) return "—";
  if (value === 0) return "0";
  if (value >= 0.01 && value < 1000) {
    return value.toLocaleString("ru-RU", { maximumFractionDigits: 4 });
  }
  return value.toExponential(digits);
}

/** Автоподбор единицы времени: с → мс → мкс → нс → пс. */
export function fmtTime(sec: number): string {
  if (!Number.isFinite(sec)) return "—";
  const abs = Math.abs(sec);
  if (abs >= 1) return `${fmt(sec, 3)} с`;
  if (abs >= 1e-3) return `${fmt(sec * 1e3, 3)} мс`;
  if (abs >= 1e-6) return `${fmt(sec * 1e6, 3)} мкс`;
  if (abs >= 1e-9) return `${fmt(sec * 1e9, 3)} нс`;
  if (abs >= 1e-12) return `${fmt(sec * 1e12, 3)} пс`;
  return `${sec.toExponential(2)} с`;
}

/** Автоподбор единицы длины: м → см → мм → мкм → нм. */
export function fmtLength(m: number): string {
  if (!Number.isFinite(m)) return "—";
  const abs = Math.abs(m);
  if (abs >= 1) return `${fmt(m, 3)} м`;
  if (abs >= 1e-2) return `${fmt(m * 100, 2)} см`;
  if (abs >= 1e-3) return `${fmt(m * 1000, 2)} мм`;
  if (abs >= 1e-6) return `${fmt(m * 1e6, 2)} мкм`;
  if (abs >= 1e-9) return `${fmt(m * 1e9, 2)} нм`;
  return `${m.toExponential(2)} м`;
}