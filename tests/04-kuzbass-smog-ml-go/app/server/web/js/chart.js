// Библиотека графиков на HTML5 Canvas с поддержкой devicePixelRatio.
const tooltip = () => document.getElementById('tooltip');

export function showTip(evt, html) {
  const t = tooltip();
  t.innerHTML = html;
  t.classList.remove('hidden');
  const pad = 14;
  let x = evt.clientX + pad, y = evt.clientY + pad;
  const r = t.getBoundingClientRect();
  if (x + r.width > window.innerWidth - 8) x = evt.clientX - r.width - pad;
  if (y + r.height > window.innerHeight - 8) y = evt.clientY - r.height - pad;
  t.style.left = `${x}px`;
  t.style.top = `${y}px`;
}
export function hideTip() { tooltip().classList.add('hidden'); }

export function setupCanvas(cv) {
  const dpr = window.devicePixelRatio || 1;
  const rect = cv.getBoundingClientRect();
  const W = Math.max(rect.width, 50), H = Math.max(rect.height, 50);
  cv.width = Math.round(W * dpr);
  cv.height = Math.round(H * dpr);
  const ctx = cv.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  return { ctx, W, H };
}

const AXIS = '#8296ab', GRID = '#1e2936';

function niceTicks(min, max, count = 5) {
  const span = max - min || 1;
  const step0 = Math.pow(10, Math.floor(Math.log10(span / count)));
  const err = span / count / step0;
  const step = step0 * (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1);
  const ticks = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) ticks.push(v);
  return ticks;
}

// lineChart: series [{name, color, dash, points:[[x, v]], right?}],
// threshold {y, label}, опционально xTicks/xFormat и правая шкала для series.right.
export function lineChart(cv, opts) {
  const { ctx, W, H } = setupCanvas(cv);
  const all = opts.series.flatMap(s => s.points);
  if (!all.length) { ctx.fillStyle = AXIS; ctx.fillText('Нет данных', 20, 30); return; }
  const hasRight = opts.series.some(s => s.right);
  const pad = { l: 52, r: hasRight ? 44 : 16, t: 14, b: 34 };
  let tMin = Infinity, tMax = -Infinity, vMin = Infinity, vMax = -Infinity;
  for (const s of opts.series) {
    for (const [t, v] of s.points) {
      if (t < tMin) tMin = t; if (t > tMax) tMax = t;
      if (!s.right) { if (v < vMin) vMin = v; if (v > vMax) vMax = v; }
    }
  }
  if (opts.threshold && opts.threshold.y > vMax) vMax = opts.threshold.y;
  const padV = (vMax - vMin) * 0.08 || 1;
  vMin = Math.max(0, vMin - padV); vMax += padV;
  const rightSeries = opts.series.find(s => s.right);
  let rMin = 0, rMax = 1;
  if (rightSeries) {
    const vs = rightSeries.points.map(p => p[1]);
    rMin = Math.min(...vs); rMax = Math.max(...vs);
    const rp = (rMax - rMin) * 0.15 || 1;
    rMin -= rp; rMax += rp;
  }
  const X = t => pad.l + (t - tMin) / (tMax - tMin || 1) * (W - pad.l - pad.r);
  const Y = v => H - pad.b - (v - vMin) / (vMax - vMin) * (H - pad.t - pad.b);
  const Y2 = v => H - pad.b - (v - rMin) / (rMax - rMin || 1) * (H - pad.t - pad.b);

  ctx.font = '11px ' + getComputedStyle(document.body).getPropertyValue('--mono');
  for (const tv of niceTicks(vMin, vMax)) {
    ctx.strokeStyle = GRID; ctx.beginPath();
    ctx.moveTo(pad.l, Y(tv)); ctx.lineTo(W - pad.r, Y(tv)); ctx.stroke();
    ctx.fillStyle = AXIS; ctx.textAlign = 'right';
    ctx.fillText(fmtNum(tv), pad.l - 6, Y(tv) + 4);
  }
  if (rightSeries) {
    ctx.textAlign = 'left';
    for (const tv of niceTicks(rMin, rMax, 4)) {
      ctx.fillStyle = rightSeries.color;
      ctx.fillText(fmtNum(tv), W - pad.r + 5, Y2(tv) + 4);
    }
  }
  const fmtX = opts.xFormat || (t => fmtDate(t, tMax - tMin));
  const tTicks = opts.xTicks || timeTicks(tMin, tMax);
  ctx.textAlign = 'center';
  for (const tt of tTicks) {
    ctx.fillStyle = AXIS;
    ctx.fillText(fmtX(tt), X(tt), H - pad.b + 16);
  }
  if (opts.threshold) {
    ctx.strokeStyle = '#ef476f'; ctx.setLineDash([6, 4]);
    ctx.beginPath(); ctx.moveTo(pad.l, Y(opts.threshold.y));
    ctx.lineTo(W - pad.r, Y(opts.threshold.y)); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = '#ef476f'; ctx.textAlign = 'right';
    ctx.fillText(opts.threshold.label, W - pad.r - 4, Y(opts.threshold.y) - 5);
  }
  for (const s of opts.series) {
    const Ys = s.right ? Y2 : Y;
    ctx.strokeStyle = s.color; ctx.lineWidth = s.width || 1.5;
    ctx.setLineDash(s.dash || []);
    ctx.beginPath();
    s.points.forEach(([t, v], i) => i ? ctx.lineTo(X(t), Ys(v)) : ctx.moveTo(X(t), Ys(v)));
    ctx.stroke(); ctx.setLineDash([]);
  }
  // Легенда.
  let lx = pad.l + 4;
  ctx.textAlign = 'left';
  for (const s of opts.series) {
    ctx.strokeStyle = s.color; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.moveTo(lx, pad.t + 4); ctx.lineTo(lx + 18, pad.t + 4); ctx.stroke();
    ctx.fillStyle = '#dbe4ee';
    ctx.fillText(s.name, lx + 24, pad.t + 8);
    lx += 34 + ctx.measureText(s.name).width;
  }
  attachLineHover(cv, opts, { X, Y, tMin, tMax, vMin, vMax, pad, W, H });
}

function attachLineHover(cv, opts, g) {
  cv.onmousemove = evt => {
    const rect = cv.getBoundingClientRect();
    const mx = evt.clientX - rect.left;
    const t = g.tMin + (mx - g.pad.l) / (g.W - g.pad.l - g.pad.r) * (g.tMax - g.tMin);
    let best = null, bestD = Infinity;
    for (const s of opts.series) {
      for (const [pt, v] of s.points) {
        const d = Math.abs(pt - t);
        if (d < bestD) { bestD = d; best = { s, pt, v }; }
      }
    }
    if (!best) return;
    const rows = opts.series.map(s => {
      const near = s.points.reduce((a, p) => Math.abs(p[0] - best.pt) < Math.abs(a[0] - best.pt) ? p : a);
      return `<span style="color:${s.color}">${s.name}: ${fmtNum(near[1])}</span>`;
    }).join('<br>');
    const extra = opts.hoverExtra ? opts.hoverExtra(best.pt) : '';
    showTip(evt, `<div class="t-title">${fmtDateFull(best.pt)}</div>${rows}${extra}`);
  };
  cv.onmouseleave = hideTip;
}

function timeTicks(tMin, tMax) {
  const span = tMax - tMin;
  const ticks = [];
  if (span > 150 * 864e5) { // месяцы
    const d = new Date(tMin);
    let m = new Date(d.getFullYear(), d.getMonth() + 1, 1);
    while (+m <= tMax) { if (+m >= tMin) ticks.push(+m); m = new Date(m.getFullYear(), m.getMonth() + 1, 1); }
  } else if (span > 864e5) { // дни: до ~12 подписей
    const step = [1, 2, 3, 5, 7, 10, 14].find(s => span / 864e5 / s <= 12) || 15;
    const d0 = new Date(tMin);
    let day = new Date(d0.getFullYear(), d0.getMonth(), d0.getDate());
    while (+day < tMin) day = new Date(+day + step * 864e5);
    while (+day <= tMax) { ticks.push(+day); day = new Date(+day + step * 864e5); }
  } else { // часы
    const step = [1, 2, 3, 6, 12].find(s => span / 36e5 / s <= 12) || 24;
    let h = new Date(Math.ceil(tMin / (step * 36e5)) * step * 36e5);
    while (+h <= tMax) { if (+h >= tMin) ticks.push(+h); h = new Date(+h + step * 36e5); }
  }
  return ticks;
}

function fmtNum(v) {
  return Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2);
}
const MONTHS = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
function fmtDate(t, span) {
  const d = new Date(t);
  return span > 40 * 864e5 ? MONTHS[d.getMonth()] : `${d.getDate()} ${MONTHS[d.getMonth()]}`;
}
export function fmtDateFull(t) {
  const d = new Date(t);
  const p = n => String(n).padStart(2, '0');
  return `${p(d.getDate())}.${p(d.getMonth() + 1)}.${d.getFullYear()} ${p(d.getHours())}:00`;
}

// hBarChart: items [{label, value, color?}] — горизонтальные бары с тултипом.
export function hBarChart(cv, items, opts = {}) {
  const { ctx, W, H } = setupCanvas(cv);
  const pad = { l: Math.min(200, W * 0.35), r: 60, t: 8, b: 8 };
  const rowH = (H - pad.t - pad.b) / items.length;
  const maxV = Math.max(...items.map(i => Math.abs(i.value))) || 1;
  const zero = opts.zeroCenter ? pad.l + (W - pad.l - pad.r) / 2 : pad.l;
  const scale = opts.zeroCenter
    ? (W - pad.l - pad.r) / 2 / maxV : (W - pad.l - pad.r) / maxV;
  cv._bars = [];
  items.forEach((item, i) => {
    const y = pad.t + i * rowH + rowH * 0.18;
    const h = rowH * 0.64;
    const len = Math.abs(item.value) * scale;
    const x = item.value >= 0 ? zero : zero - len;
    ctx.fillStyle = item.color || '#4cc9f0';
    ctx.globalAlpha = 0.9;
    ctx.fillRect(x, y, len, h);
    ctx.globalAlpha = 1;
    ctx.fillStyle = '#8296ab';
    ctx.font = '12px ' + getComputedStyle(document.body).getPropertyValue('--sans');
    ctx.textAlign = 'right';
    ctx.fillText(item.label, pad.l - 8, y + h / 2 + 4);
    ctx.textAlign = 'left';
    ctx.fillStyle = '#dbe4ee';
    ctx.font = '11px ' + getComputedStyle(document.body).getPropertyValue('--mono');
    ctx.fillText(fmtNum(item.value), (item.value >= 0 ? x + len : x) + 6, y + h / 2 + 4);
    cv._bars.push({ x, y, w: len, h, item });
  });
  cv.onmousemove = evt => {
    const r = cv.getBoundingClientRect();
    const mx = evt.clientX - r.left, my = evt.clientY - r.top;
    const bar = (cv._bars || []).find(b => mx >= b.x - 4 && mx <= b.x + b.w + 4 && my >= b.y && my <= b.y + b.h);
    if (bar) showTip(evt, `<div class="t-title">${bar.item.label}</div>${opts.tip ? opts.tip(bar.item) : fmtNum(bar.item.value)}`);
    else hideTip();
  };
  cv.onmouseleave = hideTip;
}

// polarRose: sectors [{label, mean_pm2_5, p90_pm2_5, mean_wind, hours}].
export function polarRose(cv, sectors) {
  const { ctx, W, H } = setupCanvas(cv);
  const cx = W / 2, cy = H / 2;
  const R = Math.min(W, H) / 2 - 34;
  const maxV = Math.max(...sectors.map(s => s.p90_pm2_5), 5);
  const rOf = v => R * Math.sqrt(v / maxV);
  const sector = 2 * Math.PI / 16;

  ctx.strokeStyle = GRID;
  for (let i = 1; i <= 4; i++) {
    ctx.beginPath(); ctx.arc(cx, cy, R * i / 4, 0, 2 * Math.PI); ctx.stroke();
    ctx.fillStyle = AXIS; ctx.font = '10px monospace'; ctx.textAlign = 'left';
    ctx.fillText(fmtNum(maxV * i / 4), cx + 3, cy - R * i / 4 - 2);
  }
  const labels = ['С', 'ССВ', 'СВ', 'ВСВ', 'В', 'ВЮВ', 'ЮВ', 'ЮЮВ', 'Ю', 'ЮЮЗ', 'ЮЗ', 'ЗЮЗ', 'З', 'ЗСЗ', 'СЗ', 'ССЗ'];
  cv._sectors = [];
  sectors.forEach((s, i) => {
    const a0 = -Math.PI / 2 + i * sector - sector / 2;
    const a1 = a0 + sector;
    const r = rOf(s.p90_pm2_5);
    const t = s.p90_pm2_5 / maxV;
    ctx.fillStyle = `rgba(${Math.round(76 + 160 * t)}, ${Math.round(201 - 130 * t)}, ${Math.round(240 - 100 * t)}, 0.55)`;
    ctx.beginPath(); ctx.moveTo(cx, cy); ctx.arc(cx, cy, Math.max(r, 2), a0, a1); ctx.closePath(); ctx.fill();
    ctx.strokeStyle = '#0b0f14'; ctx.stroke();
    cv._sectors.push({ a0, a1, s });
    const la = -Math.PI / 2 + i * sector;
    const major = labels[i] === 'С' || labels[i] === 'В' || labels[i] === 'Ю' || labels[i] === 'З';
    ctx.fillStyle = major ? '#dbe4ee' : '#8296ab';
    ctx.font = (major ? '700 13px ' : '10px ') + getComputedStyle(document.body).getPropertyValue('--sans');
    ctx.textAlign = 'center';
    ctx.fillText(labels[i], cx + (R + 18) * Math.cos(la), cy + (R + 18) * Math.sin(la) + 4);
  });
  cv.onmousemove = evt => {
    const r = cv.getBoundingClientRect();
    const dx = evt.clientX - r.left - cx, dy = evt.clientY - r.top - cy;
    if (Math.hypot(dx, dy) > R) return hideTip();
    let a = Math.atan2(dy, dx);
    const sec = cv._sectors.find(sc => {
      let ang = a;
      while (ang < sc.a0) ang += 2 * Math.PI;
      return ang <= sc.a1;
    });
    if (!sec) return hideTip();
    const s = sec.s;
    showTip(evt, `<div class="t-title">Сектор ${s.label}</div>` +
      `PM2.5 сред.: ${s.mean_pm2_5} мкг/м³<br>PM2.5 p90: ${s.p90_pm2_5} мкг/м³<br>` +
      `Ветер: ${s.mean_wind} м/с<br>Часов: ${s.hours}`);
  };
  cv.onmouseleave = hideTip;
}

// heatMatrix: 2x2 confusion matrix with hover.
export function heatMatrix(cv, labels, m, title) {
  const { ctx, W, H } = setupCanvas(cv);
  const pad = { l: 110, t: 46, r: 10, b: 10 };
  const cw = (W - pad.l - pad.r) / 2, ch = (H - pad.t - pad.b) / 2;
  const maxV = Math.max(...m.flat(), 1);
  ctx.font = '12px ' + getComputedStyle(document.body).getPropertyValue('--sans');
  ctx.fillStyle = '#dbe4ee'; ctx.textAlign = 'left';
  ctx.fillText(title, 8, 18);
  const cells = [];
  const captions = [['Не НМУ', 'Прогноз: нет'], ['НМУ', 'Прогноз: НМУ']];
  for (let i = 0; i < 2; i++) {
    ctx.fillStyle = '#8296ab'; ctx.textAlign = 'right';
    ctx.fillText(`Факт: ${captions[i][0]}`, pad.l - 8, pad.t + i * ch + ch / 2 + 4);
    ctx.textAlign = 'center';
    ctx.fillText(captions[i][1], pad.l + i * cw + cw / 2, pad.t - 8);
    for (let j = 0; j < 2; j++) {
      const v = m[i][j];
      const t = v / maxV;
      const good = i === j;
      ctx.fillStyle = good ? `rgba(61,220,151,${0.12 + 0.6 * t})` : `rgba(239,71,111,${0.12 + 0.6 * t})`;
      ctx.fillRect(pad.l + j * cw + 2, pad.t + i * ch + 2, cw - 4, ch - 4);
      ctx.fillStyle = '#fff';
      ctx.font = '700 18px monospace';
      ctx.fillText(String(v), pad.l + j * cw + cw / 2, pad.t + i * ch + ch / 2 + 6);
      cells.push({ x: pad.l + j * cw, y: pad.t + i * ch, w: cw, h: ch, v, i, j });
    }
  }
  cv.onmousemove = evt => {
    const r = cv.getBoundingClientRect();
    const c = cells.find(c => evt.clientX - r.left >= c.x && evt.clientX - r.left <= c.x + c.w &&
      evt.clientY - r.top >= c.y && evt.clientY - r.top <= c.y + c.h);
    if (c) showTip(evt, `${labels[c.i][c.j]}: ${c.v} часов`);
    else hideTip();
  };
  cv.onmouseleave = hideTip;
}