/* Basalt Telemetry Explorer — no external deps, all charts drawn as SVG. */
"use strict";

const PROFILES = DATA.profiles;
const FAILED = DATA.failed;
const KPI = DATA.kpi;

const state = {
  theme: "dark",
  filter: "all",
  sortKey: "profile",
  sortDir: 1,
};

// ---------- theme ----------
function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}
function applyTheme(theme) {
  state.theme = theme;
  document.documentElement.setAttribute("data-theme", theme);
  document.getElementById("themeToggle").textContent =
    theme === "dark" ? "☾ Тёмная" : "☀ Светлая";
  renderAll();
}

// ---------- helpers ----------
const byName = Object.fromEntries(PROFILES.map(p => [p.profile, p]));
function filtered() {
  return state.filter === "all" ? PROFILES : PROFILES.filter(p => p.drafter_group === state.filter);
}
function fmt(v, d = 2) {
  return v == null ? "—" : Number(v).toFixed(d);
}
function esc(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
function niceTicks(max, count = 5) {
  const step = Math.pow(10, Math.floor(Math.log10(max / count)));
  for (const m of [1, 2, 2.5, 5, 10]) {
    if (max / (step * m) <= count) return step * m;
  }
  return step * 10;
}
function svgEl(w, h) {
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" xmlns="http://www.w3.org/2000/svg">`;
}

// ---------- failed-run note ----------
function renderNote() {
  const el = document.getElementById("failedNote");
  if (!FAILED.length) { el.hidden = true; return; }
  el.hidden = false;
  el.innerHTML = FAILED.map(f =>
    `<b>⚠ Профиль «${esc(f.profile)}» (${esc(f.drafter_group)}) упал:</b> ${esc(f.error)} — ` +
    `последняя строка сервера: <code>${esc(f.tail_last)}</code>. В метриках пропущен.`
  ).join("<br>");
}

// ---------- KPI ----------
function renderKPI() {
  const grid = document.getElementById("kpiGrid");
  const best = byName[KPI.best];
  const [c1, c2] = KPI.compare.map(n => byName[n]);
  const cards = [
    { label: "Старт сервера", unit: "с", key: "ready_s", better: "low",
      title: `Лучший повседневный профиль: ${best.profile}` },
    { label: "Свободная RAM после загрузки", unit: "ГиБ", key: "ram_free_gib", better: "high",
      title: best.profile },
    { label: "Время 5 ходов LoRA (go·ru·long1-3)", unit: "с", key: "lora_total_s", better: "low",
      title: best.profile },
    { label: "TTFT на 32K (cold prefill)", unit: "с", key: "ttft_32k_s", better: "low",
      title: best.profile },
  ];
  grid.innerHTML = cards.map(c => {
    const v = best[c.key];
    const rows = [c1, c2].map(o => {
      const name = o.profile === c2.profile ? "kv=int8 (mtp-int8-direct)" : o.profile;
      const d = v - o[c.key];
      const win = c.better === "low" ? d < 0 : d > 0;
      const cls = win ? "good" : "bad";
      const sign = d > 0 ? "+" : "";
      return `<div class="vs"><span>vs ${esc(name)}: ${fmt(o[c.key])} ${c.unit} ` +
             `<span class="${cls}">(${sign}${fmt(d)})</span></span></div>`;
    }).join("");
    return `<div class="kpi">
      <div class="label">${esc(c.label)} · <b>${esc(c.title)}</b></div>
      <div class="value">${fmt(v)}<span class="unit">${c.unit}</span></div>
      ${rows}
    </div>`;
  }).join("");
}

// ---------- Chart 1: horizontal bars LoRA vs base ----------
function renderBarChart() {
  const host = document.getElementById("barChart");
  const W = Math.max(320, host.clientWidth || 900);
  const rows = filtered();
  const mobile = W < 620;
  const labelCol = mobile ? 0 : Math.min(230, Math.round(W * 0.27));
  const barH = 13, gapIn = 3, groupGap = 15, top = mobile ? 42 : 26;
  const valueW = 46;
  const H = top + rows.length * (2 * barH + gapIn + groupGap) + 8;
  const maxV = Math.max(...rows.map(p => Math.max(p.lora_total_s || 0, p.base_total_s))) * 1.06;
  const plotW = W - labelCol - valueW - 8;
  const x = v => (v / maxV) * plotW;

  let s = svgEl(W, H);
  s += `<text x="0" y="${mobile ? 13 : 14}" fill="${cssVar('--muted')}" font-size="11">сумма wall time 5 ходов, с</text>`;
  // grid
  const step = niceTicks(maxV, 6);
  for (let v = step; v < maxV; v += step) {
    s += `<line x1="${labelCol + x(v)}" y1="${top - 6}" x2="${labelCol + x(v)}" y2="${H - 4}" stroke="${cssVar('--grid')}" stroke-width="1"/>`;
    s += `<text x="${labelCol + x(v)}" y="${top - 10}" fill="${cssVar('--muted')}" font-size="10" text-anchor="middle">${v}</text>`;
  }
  rows.forEach((p, i) => {
    const gy = top + i * (2 * barH + gapIn + groupGap);
    const pairs = [
      { v: p.lora_total_s, color: cssVar('--accent'), name: "LoRA" },
      { v: p.base_total_s, color: cssVar('--accent2'), name: "база" },
    ];
    if (mobile) {
      s += `<text x="0" y="${gy + 9}" fill="${cssVar('--text')}" font-size="11" font-weight="600">${esc(p.profile)}</text>`;
    } else {
      s += `<text x="${labelCol - 8}" y="${gy + 10 + barH / 2}" fill="${cssVar('--text')}" font-size="11.5" text-anchor="end">${esc(p.profile)}</text>`;
    }
    pairs.forEach((pr, j) => {
      const y = mobile ? gy + 14 + j * (barH + gapIn) : gy + j * (barH + gapIn);
      const bw = pr.v == null ? 0 : Math.max(2, x(pr.v));
      if (pr.v != null)
        s += `<rect x="${labelCol}" y="${y}" width="${bw}" height="${barH}" rx="2" fill="${pr.color}"/>`;
      s += `<text x="${labelCol + (pr.v == null ? 6 : bw + 6)}" y="${y + barH - 2.5}" fill="${cssVar('--muted')}" font-size="10.5">${pr.v == null ? "— нет LoRA" : fmt(pr.v, 2)}</text>`;
    });
  });
  host.innerHTML = s + "</svg>";
  document.getElementById("barLegend").innerHTML =
    `<span><span class="sw" style="background:${cssVar('--accent')}"></span>LoRA (qwen4-open)</span>` +
    `<span><span class="sw" style="background:${cssVar('--accent2')}"></span>база (qwen4-local)</span>`;
}

// ---------- Chart 2: dual axis deep/stretch ----------
function renderDualChart() {
  const host = document.getElementById("dualChart");
  const W = Math.max(320, host.clientWidth || 900);
  const items = filtered().flatMap(p => {
    const out = [];
    if (p.deep) out.push({ p, run: p.deep, kind: "deep", tokens: "97K" });
    if (p.stretch) out.push({ p, run: p.stretch, kind: "stretch", tokens: "227K" });
    return out;
  });
  const H = 360;
  const mobile = W < 620;
  const m = { l: 52, r: 58, t: 46, b: mobile ? 96 : 62 };
  const plotW = W - m.l - m.r, plotH = H - m.t - m.b;

  const maxT = Math.max(...items.map(i => i.run.ttft_s)) * 1.15;
  const maxD = Math.max(...items.map(i => i.run.decode_tps)) * 1.15;
  const yT = v => m.t + plotH - (v / maxT) * plotH;
  const yD = v => m.t + plotH - (v / maxD) * plotH;

  let s = svgEl(W, H);
  // grid + left axis (TTFT)
  const stepT = niceTicks(maxT, 5);
  for (let v = stepT; v <= maxT; v += stepT) {
    const y = yT(v);
    s += `<line x1="${m.l}" y1="${y}" x2="${W - m.r}" y2="${y}" stroke="${cssVar('--grid')}"/>`;
    s += `<text x="${m.l - 6}" y="${y + 3.5}" fill="${cssVar('--accent3')}" font-size="10.5" text-anchor="end">${fmt(v, 0)}</text>`;
  }
  // right axis (decode)
  const stepD = niceTicks(maxD, 5);
  for (let v = stepD; v <= maxD; v += stepD) {
    s += `<text x="${W - m.r + 6}" y="${yD(v) + 3.5}" fill="${cssVar('--accent4')}" font-size="10.5">${fmt(v, 0)}</text>`;
  }
  s += `<text x="${m.l - 6}" y="${m.t - 10}" fill="${cssVar('--accent3')}" font-size="10.5" text-anchor="end">TTFT, с</text>`;
  s += `<text x="${W - m.r + 6}" y="${m.t - 10}" fill="${cssVar('--accent4')}" font-size="10.5">tok/s</text>`;

  if (!items.length) {
    s += `<text x="${W / 2}" y="${H / 2}" fill="${cssVar('--muted')}" font-size="13" text-anchor="middle">нет прогонов deep/stretch для выбранного драфтера</text>`;
    host.innerHTML = s + "</svg>";
    return;
  }

  const groupW = plotW / items.length;
  const barW = Math.min(34, groupW * 0.26);
  items.forEach((it, i) => {
    const cx = m.l + groupW * i + groupW / 2;
    const tH = plotH * (it.run.ttft_s / maxT);
    const dH = plotH * (it.run.decode_tps / maxD);
    const x1 = cx - barW - 4, x2 = cx + 4;
    s += `<rect x="${x1}" y="${m.t + plotH - tH}" width="${barW}" height="${tH}" rx="3" fill="${cssVar('--accent3')}"/>`;
    s += `<rect x="${x2}" y="${m.t + plotH - dH}" width="${barW}" height="${dH}" rx="3" fill="${cssVar('--accent4')}"/>`;
    s += `<text x="${x1 + barW / 2}" y="${m.t + plotH - tH - 5}" fill="${cssVar('--text')}" font-size="11" text-anchor="middle" font-weight="600">${fmt(it.run.ttft_s, 1)}</text>`;
    s += `<text x="${x2 + barW / 2}" y="${m.t + plotH - dH - 5}" fill="${cssVar('--text')}" font-size="11" text-anchor="middle" font-weight="600">${fmt(it.run.decode_tps, 1)}</text>`;
    s += `<text x="${cx}" y="${m.t + plotH + 16}" fill="${cssVar('--text')}" font-size="${mobile ? 8.5 : 11}" text-anchor="middle">${it.kind} ${it.tokens}</text>`;
    if (mobile) {
      // rotated profile name so 4 groups fit into 390px
      s += `<text transform="rotate(-38 ${cx} ${m.t + plotH + 30})" x="${cx}" y="${m.t + plotH + 30}" fill="${cssVar('--muted')}" font-size="9" text-anchor="end">${esc(it.p.profile)}</text>`;
    } else {
      s += `<text x="${cx}" y="${m.t + plotH + 30}" fill="${cssVar('--muted')}" font-size="10" text-anchor="middle">${esc(it.p.profile)}</text>`;
    }
  });
  host.innerHTML = s + "</svg>";
  document.getElementById("dualLegend").innerHTML =
    `<span><span class="sw" style="background:${cssVar('--accent3')}"></span>Prefill TTFT — левая ось (с)</span>` +
    `<span><span class="sw" style="background:${cssVar('--accent4')}"></span>Decode — правая ось (tok/s)</span>`;
}

// ---------- Chart 3: scatter RAM vs 5-run LoRA ----------
function renderScatter() {
  const host = document.getElementById("scatterChart");
  const W = Math.max(320, host.clientWidth || 900);
  const H = 470;
  const m = { l: 56, r: 34, t: 30, b: 52 };
  const plotW = W - m.l - m.r, plotH = H - m.t - m.b;
  const pts = filtered().filter(p => p.lora_total_s != null);

  const xs = pts.map(p => p.ram_free_gib), ys = pts.map(p => p.lora_total_s);
  const x0 = Math.floor(Math.min(...xs) - 1), x1 = Math.ceil(Math.max(...xs) + 1);
  const y0 = Math.floor(Math.min(...ys) - 1), y1 = Math.ceil(Math.max(...ys) + 1);
  const X = v => m.l + ((v - x0) / (x1 - x0)) * plotW;
  const Y = v => m.t + plotH - ((v - y0) / (y1 - y0)) * plotH;

  let s = svgEl(W, H);
  const stepX = niceTicks(x1 - x0, 6), stepY = niceTicks(y1 - y0, 5);
  for (let v = Math.ceil(x0 / stepX) * stepX; v <= x1; v += stepX) {
    s += `<line x1="${X(v)}" y1="${m.t}" x2="${X(v)}" y2="${m.t + plotH}" stroke="${cssVar('--grid')}"/>`;
    s += `<text x="${X(v)}" y="${m.t + plotH + 16}" fill="${cssVar('--muted')}" font-size="10.5" text-anchor="middle">${fmt(v, 1)}</text>`;
  }
  for (let v = Math.ceil(y0 / stepY) * stepY; v <= y1; v += stepY) {
    s += `<line x1="${m.l}" y1="${Y(v)}" x2="${W - m.r}" y2="${Y(v)}" stroke="${cssVar('--grid')}"/>`;
    s += `<text x="${m.l - 6}" y="${Y(v) + 3.5}" fill="${cssVar('--muted')}" font-size="10.5" text-anchor="end">${fmt(v, 1)}</text>`;
  }
  s += `<text x="${m.l + plotW / 2}" y="${H - 8}" fill="${cssVar('--muted')}" font-size="11.5" text-anchor="middle">свободная RAM после загрузки, ГиБ</text>`;
  s += `<text x="14" y="${m.t + plotH / 2}" fill="${cssVar('--muted')}" font-size="11.5" text-anchor="middle" transform="rotate(-90 14 ${m.t + plotH / 2})">время 5 ходов LoRA, с</text>`;

  // optimum zone (daily): direct nvfp4 MTP cluster; label goes BELOW the rect
  const zone = pts.filter(p => p.ple === "direct" && p.kv === "nvfp4" && p.drafter_group === "MTP");
  if (zone.length) {
    const zx0 = Math.min(...zone.map(p => p.ram_free_gib)) - 0.55;
    const zx1 = Math.max(...zone.map(p => p.ram_free_gib)) + 0.55;
    const zy0 = Math.min(...zone.map(p => p.lora_total_s)) - 0.6;
    const zy1 = Math.max(...zone.map(p => p.lora_total_s)) + 0.6;
    s += `<rect x="${X(zx0)}" y="${Y(zy1)}" width="${X(zx1) - X(zx0)}" height="${Y(zy0) - Y(zy1)}" rx="10" fill="${cssVar('--zone')}" stroke="${cssVar('--accent')}" stroke-dasharray="5 4"/>`;
    const zlY = Math.min(Y(zy0) + 16, m.t + plotH - 4);
    const zlX = Math.min(X(zx0) + 4, W - m.r - 90);
    s += `<text x="${zlX}" y="${zlY}" fill="${cssVar('--accent')}" font-size="10.5" font-weight="600">daily optimum</text>`;
  }

  // point positions + greedy label placement (right/left/above/below, no overlaps)
  const P = pts.map(p => ({ p, x: X(p.ram_free_gib), y: Y(p.lora_total_s) }));
  P.sort((a, b) => (b.p.profile === KPI.best) - (a.p.profile === KPI.best) || a.y - b.y);
  const placed = [];
  const fs = W < 620 ? 8.5 : 9.5;
  P.forEach(pt => {
    const txt = pt.p.profile;
    const tw = txt.length * fs * 0.6 + 8, th = fs + 3.5;
    const midX = m.l + plotW * 0.55;
    const rightFirst = pt.x <= midX;
    // candidate ladder: (side, baseline-dy); box = [baseline-9.5, baseline+3.5]
    const mk = (side, baseline) => ({
      x: side === "r" ? pt.x + 10 : side === "l" ? pt.x - 10 : pt.x,
      y: baseline,
      anchor: side === "r" ? "start" : side === "l" ? "end" : "middle",
      bx: side === "r" ? pt.x + 10 : side === "l" ? pt.x - 10 - tw : pt.x - tw / 2,
      by: baseline - fs - 1,
    });
    // absolute row grid so every label gets its own horizontal band
    const rowGap = th + 2.5;
    const rows = [];
    for (let r = m.t + fs + 2; r <= m.t + plotH - 4; r += rowGap) rows.push(r);
    rows.sort((a, b) => Math.abs(a - pt.y) - Math.abs(b - pt.y));
    const alt = rightFirst ? "l" : "r";
    const cands = [];
    for (const r of rows) {
      cands.push(mk(rightFirst ? "r" : "l", r), mk(alt, r), mk("m", r));
    }
    // obstacles: other points' circles
    const obstacles = P.filter(o => o !== pt).map(o => ({ x0: o.x - 7, y0: o.y - 7, x1: o.x + 7, y1: o.y + 7 }));
    const ok = (b) => {
      if (b.x0 < m.l || b.x1 > W - m.r || b.y0 < m.t || b.y1 > m.t + plotH) return false;
      const hit = (q) => b.x0 < q.x1 && b.x1 > q.x0 && b.y0 < q.y1 && b.y1 > q.y0;
      return !placed.some(hit) && !obstacles.some(hit);
    };
    const lim = W - m.r, lo = m.l;
    const clampC = (c) => {
      const cc = { ...c };
      if (c.anchor === "start") cc.x = Math.min(c.x, lim - tw);
      else if (c.anchor === "end") cc.x = Math.max(c.x, lo + tw);
      else cc.x = Math.min(Math.max(c.x, lo + tw / 2), lim - tw / 2);
      cc.bx = cc.x - (c.anchor === "start" ? 0 : c.anchor === "end" ? tw : tw / 2);
      return cc;
    };
    let box = { x0: pt.x + 10, y0: pt.y - 6, x1: pt.x + 10 + tw, y1: pt.y + 7 };
    pt.label = clampC({ x: pt.x + 10, y: pt.y + 3.5, anchor: "start" });
    for (const c0 of cands) {
      const c = clampC(c0);
      const b = { x0: c.bx, y0: c.by, x1: c.bx + tw, y1: c.by + th };
      if (ok(b)) { box = b; pt.label = c; break; }
    }
    placed.push(box);
  });
  // points first (circles under labels)
  P.forEach(pt => {
    const isBest = pt.p.profile === KPI.best;
    const r = isBest ? 6.5 : 4.5;
    s += `<circle cx="${pt.x}" cy="${pt.y}" r="${r}" fill="${isBest ? cssVar('--accent4') : cssVar('--accent2')}" stroke="${cssVar('--panel')}" stroke-width="1.5"/>`;
  });
  // then labels with halo so they stay readable over grid/zone
  P.forEach(pt => {
    const isBest = pt.p.profile === KPI.best;
    s += `<text x="${pt.label.x}" y="${pt.label.y}" text-anchor="${pt.label.anchor}" font-size="${fs}" font-weight="${isBest ? 700 : 400}" fill="${isBest ? cssVar('--accent4') : cssVar('--text')}" stroke="${cssVar('--panel')}" stroke-width="3" paint-order="stroke">${esc(pt.p.profile)}</text>`;
  });

  host.innerHTML = s + "</svg>";
  document.getElementById("scatterLegend").innerHTML =
    `<span><span class="sw" style="background:${cssVar('--accent2')}"></span>профиль</span>` +
    `<span><span class="sw" style="background:${cssVar('--accent4')}"></span>${esc(KPI.best)}</span>` +
    `<span style="color:${cssVar('--accent')}">▢ daily optimum (direct nvfp4 MTP)</span>`;
}

// ---------- table ----------
const COLS = [
  { key: "profile", label: "Профиль", num: false },
  { key: "drafter_group", label: "Драфтер", num: false },
  { key: "spec", label: "spec", num: true },
  { key: "kv", label: "KV", num: false },
  { key: "ple", label: "PLE", num: false },
  { key: "ready_s", label: "Старт, с", num: true },
  { key: "ram_free_gib", label: "RAM своб., ГиБ", num: true },
  { key: "lora_total_s", label: "5 ходов LoRA, с", num: true },
  { key: "base_total_s", label: "5 ходов база, с", num: true },
  { key: "ttft_32k_s", label: "TTFT 32K, с", num: true },
  { key: "png_ttft_s", label: "PNG TTFT, с", num: true },
  { key: "return_ttft_s", label: "Return TTFT, с", num: true },
  { key: "deep", label: "deep 97K TTFT", num: true, get: p => p.deep && p.deep.ttft_s },
  { key: "stretch", label: "stretch 227K TTFT", num: true, get: p => p.stretch && p.stretch.ttft_s },
];
function renderTable() {
  const rows = [...filtered()].sort((a, b) => {
    const col = COLS.find(c => c.key === state.sortKey);
    const va = col.get ? col.get(a) : a[col.key];
    const vb = col.get ? col.get(b) : b[col.key];
    if (va == null && vb == null) return 0;
    if (va == null) return 1;
    if (vb == null) return -1;
    const cmp = typeof va === "number" ? va - vb : String(va).localeCompare(String(vb));
    return cmp * state.sortDir;
  });
  let html = "<thead><tr>" + COLS.map(c => {
    const arrow = c.key === state.sortKey ? ` <span class="arrow">${state.sortDir > 0 ? "▲" : "▼"}</span>` : "";
    return `<th data-key="${c.key}">${esc(c.label)}${arrow}</th>`;
  }).join("") + "</tr></thead><tbody>";
  html += rows.map(p => "<tr>" + COLS.map(c => {
    const v = c.get ? c.get(p) : p[c.key];
    if (c.key === "profile")
      return `<td><b>${esc(v)}</b>${p.profile === KPI.best ? " ★" : ""}</td>`;
    if (c.key === "drafter_group") return `<td><span class="tag">${esc(v)}</span></td>`;
    if (c.num) return `<td class="num">${fmt(v)}</td>`;
    return `<td>${esc(v == null ? "—" : v)}</td>`;
  }).join("") + "</tr>").join("");
  html += "</tbody>";
  const table = document.getElementById("dataTable");
  table.innerHTML = html;
  table.querySelectorAll("th").forEach(th => th.addEventListener("click", () => {
    const k = th.dataset.key;
    if (state.sortKey === k) state.sortDir *= -1;
    else { state.sortKey = k; state.sortDir = 1; }
    renderTable();
  }));
}

// ---------- wiring ----------
function renderAll() {
  renderNote();
  renderKPI();
  renderBarChart();
  renderDualChart();
  renderScatter();
  renderTable();
}

document.getElementById("themeToggle").addEventListener("click", () =>
  applyTheme(state.theme === "dark" ? "light" : "dark"));

document.querySelectorAll("#drafterFilter .chip").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#drafterFilter .chip").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    state.filter = btn.dataset.group;
    renderBarChart(); renderDualChart(); renderScatter(); renderTable();
  });
});

let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(renderAll, 120);
});

const urlTheme = new URLSearchParams(location.search).get("theme");
applyTheme(urlTheme === "light" ? "light" : "dark");