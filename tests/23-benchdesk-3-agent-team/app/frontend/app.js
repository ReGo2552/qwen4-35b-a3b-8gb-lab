'use strict';

/* BenchDesk SPA. Vanilla ES6, no dependencies.
   All user/LLM text is rendered via textContent (XSS-safe). */

const API = {
  async req(path, opts = {}) {
    const res = await fetch(path, opts);
    if (res.status === 204) return null;
    let body = null;
    const ct = res.headers.get('Content-Type') || '';
    if (ct.includes('json')) body = await res.json();
    else body = await res.text();
    if (!res.ok) {
      const msg = body && body.error ? body.error : `HTTP ${res.status}`;
      throw new Error(msg);
    }
    return body;
  },
  get(p) { return this.req(p); },
  post(p, data) {
    return this.req(p, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data || {}),
    });
  },
  del(p) { return this.req(p, { method: 'DELETE' }); },
};

const state = {
  runs: [],
  suites: [],
  compare: null,
  pollTimer: null,
};

const $ = (id) => document.getElementById(id);

/* ---------- helpers ---------- */

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') node.className = v;
    else if (k === 'text') node.textContent = v;
    else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined) node.setAttribute(k, v);
  }
  for (const c of children) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return node;
}

const SVG_NS = 'http://www.w3.org/2000/svg';

function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'text') node.textContent = v;
    else node.setAttribute(k, v);
  }
  for (const c of children) if (c) node.append(c);
  return node;
}

function fmt(n, digits = 1) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return '—';
  return Number(n).toFixed(digits);
}

function fmtDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const p = (x) => String(x).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function statusBadge(status) {
  return el('span', { class: `badge badge-${status}`, text: status });
}

function setApiError(msg) {
  const banner = $('api-error');
  if (msg) {
    $('api-error-text').textContent = msg;
    banner.hidden = false;
  } else {
    banner.hidden = true;
  }
}

/* ---------- theme ---------- */

function initTheme() {
  // URL param wins for screenshots: ?theme=dark
  const params = new URLSearchParams(location.search);
  const urlTheme = params.get('theme');
  let theme = urlTheme || localStorage.getItem('benchdesk-theme') || 'light';
  if (theme !== 'dark' && theme !== 'light') theme = 'light';
  applyTheme(theme);
  $('theme-toggle').addEventListener('click', () => {
    const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    applyTheme(next);
    localStorage.setItem('benchdesk-theme', next);
  });
}

function applyTheme(theme) {
  if (theme === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
  else document.documentElement.removeAttribute('data-theme');
  $('theme-toggle').textContent = theme === 'dark' ? 'Светлая тема' : 'Тёмная тема';
}

/* ---------- tabs (hash routing) ---------- */

const TABS = ['runs', 'compare', 'suites'];

function activeTab() {
  const h = location.hash.replace('#', '');
  return TABS.includes(h) ? h : 'runs';
}

function showTab(name) {
  for (const t of TABS) {
    $(`tab-${t}`).hidden = t !== name;
  }
  document.querySelectorAll('.tab').forEach((a) => {
    a.classList.toggle('active', a.dataset.tab === name);
  });
}

window.addEventListener('hashchange', () => showTab(activeTab()));

/* ---------- health ---------- */

async function checkHealth() {
  const dot = $('health-dot');
  const txt = $('health-text');
  try {
    const h = await API.get('/health');
    dot.className = 'dot dot-ok';
    txt.textContent = `сервер: ${h.status} v${h.version}`;
    return true;
  } catch {
    dot.className = 'dot dot-bad';
    txt.textContent = 'сервер недоступен';
    return false;
  }
}

/* ---------- KPI ---------- */

function renderKpis() {
  const grid = $('kpi-grid');
  grid.textContent = '';
  const runs = state.runs;
  const completed = runs.filter((r) => r.status === 'completed');
  let bestTps = null;
  let bestTtft = null;
  let passSum = 0;
  for (const r of completed) {
    const s = r.summary || {};
    if (bestTps === null || s.decode_tps_p50 > bestTps) bestTps = s.decode_tps_p50;
    if (bestTtft === null || (s.ttft_p50_ms > 0 && s.ttft_p50_ms < bestTtft)) bestTtft = s.ttft_p50_ms;
    passSum += s.pass_rate || 0;
  }
  const avgPass = completed.length ? (passSum / completed.length) * 100 : null;

  const cards = [
    { label: 'Всего прогонов', value: String(runs.length), sub: `${completed.length} завершено` },
    { label: 'Лучший Decode p50', value: bestTps === null ? '—' : `${fmt(bestTps)} tok/s`, sub: 'по завершённым прогонам' },
    { label: 'Лучший TTFT p50', value: bestTtft === null ? '—' : `${fmt(bestTtft)} мс`, sub: 'меньше = лучше' },
    { label: 'Средний Pass Rate', value: avgPass === null ? '—' : `${fmt(avgPass)}%`, sub: 'по завершённым прогонам' },
  ];
  for (const c of cards) {
    grid.append(el('div', { class: 'kpi' },
      el('p', { class: 'kpi-label', text: c.label }),
      el('p', { class: 'kpi-value', text: c.value }),
      el('p', { class: 'kpi-sub', text: c.sub }),
    ));
  }
}

/* ---------- runs table ---------- */

function filteredRuns() {
  const sid = $('filter-suite').value;
  const st = $('filter-status').value;
  return state.runs.filter((r) => (!sid || r.suite_id === sid) && (!st || r.status === st));
}

function renderRunsTable() {
  const tbody = $('runs-tbody');
  tbody.textContent = '';
  const runs = filteredRuns();
  if (!runs.length) {
    tbody.append(el('tr', {}, el('td', {
      class: 'empty-cell',
      colspan: '7',
      text: state.runs.length
        ? 'Под выбранные фильтры прогонов нет. Сбросьте фильтры.'
        : 'Прогонов пока нет. Создайте сьют и запустите первый прогон во вкладке «Сьюты и запуск».',
    })));
    return;
  }
  for (const r of runs) {
    const s = r.summary || {};
    const active = r.status === 'running' || r.status === 'queued';
    const actions = el('div', { class: 'actions' },
      el('button', { class: 'btn btn-small', type: 'button', text: 'Детали', onclick: () => openInspector(r.id) }),
      el('a', {
        class: 'btn btn-small',
        href: `/api/runs/${encodeURIComponent(r.id)}/export?format=markdown`,
        download: `${r.id}.md`,
        text: 'MD',
      }),
      el('a', {
        class: 'btn btn-small',
        href: `/api/runs/${encodeURIComponent(r.id)}/export?format=json`,
        download: `${r.id}.json`,
        text: 'JSON',
      }),
    );
    if (active) {
      actions.append(el('button', {
        class: 'btn btn-small btn-danger', type: 'button', text: 'Отменить',
        onclick: () => cancelRun(r.id),
      }));
    } else {
      actions.append(el('button', {
        class: 'btn btn-small btn-danger', type: 'button', text: 'Удалить',
        onclick: () => deleteRun(r.id),
      }));
    }
    tbody.append(el('tr', {},
      el('td', {},
        el('div', { class: 'run-cell-main', text: r.label }),
        el('div', { class: 'run-cell-sub', text: `${r.suite_name} · ${fmtDate(r.created_at)}` }),
      ),
      el('td', {}, statusBadge(r.status)),
      el('td', {}, el('div', {
        class: 'params',
        text: `${r.model} · T=${fmt(r.temperature, 2)} · min_p=${fmt(r.min_p, 2)} · conc=${r.concurrency}`,
      })),
      el('td', { class: 'num', text: `${fmt((s.pass_rate || 0) * 100)}%` }),
      el('td', { class: 'num', text: fmt(s.ttft_p50_ms) }),
      el('td', { class: 'num', text: fmt(s.decode_tps_p50) }),
      el('td', {}, actions),
    ));
  }
}

function renderSuiteSelects() {
  for (const id of ['filter-suite', 'run-suite']) {
    const sel = $(id);
    const prev = sel.value;
    sel.textContent = '';
    if (id === 'run-suite') sel.append(el('option', { value: '', text: '— выберите сьют —' }));
    else sel.append(el('option', { value: '', text: 'Все сьюты' }));
    for (const s of state.suites) {
      sel.append(el('option', { value: s.id, text: s.name }));
    }
    if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
  }
}

async function cancelRun(id) {
  try {
    await API.post(`/api/runs/${encodeURIComponent(id)}/cancel`);
    await loadRuns();
  } catch (e) {
    setApiError(`Не удалось отменить прогон: ${e.message}`);
  }
}

async function deleteRun(id) {
  if (!confirm('Удалить прогон? Действие необратимо.')) return;
  try {
    await API.del(`/api/runs/${encodeURIComponent(id)}`);
    await loadRuns();
  } catch (e) {
    setApiError(`Не удалось удалить прогон: ${e.message}`);
  }
}

/* ---------- run inspector ---------- */

function openInspector(runId) {
  const run = state.runs.find((r) => r.id === runId);
  if (!run) return;
  $('modal-title').textContent = `Прогон: ${run.label}`;
  const body = $('modal-body');
  body.textContent = '';

  const s = run.summary || {};
  body.append(el('div', { class: 'inspector-meta' },
    el('span', { text: `Статус: ` }), statusBadge(run.status),
    el('span', { text: `Модель: ${run.model}` }),
    el('span', { text: `T=${fmt(run.temperature, 2)}, min_p=${fmt(run.min_p, 2)}` }),
    el('span', { text: `Concurrency: ${run.concurrency}` }),
    el('span', { text: `Сьют: ${run.suite_name}` }),
    el('span', { text: `Создан: ${fmtDate(run.created_at)}` }),
  ));

  const results = run.results || [];
  const charts = el('div', { class: 'inspector-charts' },
    el('div', { class: 'card' },
      el('h4', { text: 'Decode (tok/s) по кейсам' }),
      barChartSvg(results.map((r) => ({ label: r.case_id, value: r.decode_tps })), { unit: '', digits: 1 }),
    ),
    el('div', { class: 'card' },
      el('h4', { text: 'TTFT (мс) по кейсам' }),
      barChartSvg(results.map((r) => ({ label: r.case_id, value: r.ttft_ms })), { unit: '', digits: 0 }),
    ),
  );
  if (results.length) body.append(charts);
  else body.append(el('p', { class: 'empty', text: 'Результатов по кейсам пока нет: прогон ещё выполняется.' }));

  if (results.length) {
    const wrap = el('div', { class: 'table-wrap' });
    const table = el('table', {},
      el('thead', {}, el('tr', {},
        el('th', { text: 'Кейс' }),
        el('th', { text: 'Статус' }),
        el('th', { text: 'Passed' }),
        el('th', { class: 'num', text: 'TTFT, мс' }),
        el('th', { class: 'num', text: 'Decode, tok/s' }),
        el('th', { text: 'Missing / ошибка' }),
        el('th', { text: 'Вывод (превью)' }),
      )),
      el('tbody', {}, ...results.map((r) => el('tr', {},
        el('td', {},
          el('div', { class: 'run-cell-main', text: r.case_id }),
          el('div', { class: 'run-cell-sub', text: r.case_name }),
        ),
        el('td', {}, statusBadge(r.status)),
        el('td', { text: r.passed ? 'да' : 'нет' }),
        el('td', { class: 'num', text: fmt(r.ttft_ms) }),
        el('td', { class: 'num', text: fmt(r.decode_tps) }),
        el('td', {},
          r.error ? el('div', { class: 'error-text', text: r.error }) : null,
          r.missing_substrings && r.missing_substrings.length
            ? el('div', { class: 'missing-list', text: `нет подстрок: ${r.missing_substrings.join(', ')}` })
            : (!r.error ? el('span', { class: 'verdict-neutral', text: '—' }) : null),
        ),
        el('td', {}, r.output_text ? el('div', { class: 'output-preview', text: r.output_text.slice(0, 220) }) : el('span', { class: 'verdict-neutral', text: '—' })),
      ))),
    );
    wrap.append(table);
    body.append(wrap);
  }

  $('modal-backdrop').hidden = false;
  $('modal-close').focus();
}

function closeInspector() {
  $('modal-backdrop').hidden = true;
}

/* ---------- SVG bar chart (single series) ---------- */

function barChartSvg(items, opts = {}) {
  const digits = opts.digits ?? 1;
  const W = 480;
  const H = 220;
  const padL = 44;
  const padR = 10;
  const padT = 26;
  const padB = 58;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const maxV = Math.max(1, ...items.map((i) => i.value || 0));
  const niceMax = niceCeil(maxV);

  const root = svg('svg', {
    viewBox: `0 0 ${W} ${H}`,
    width: '100%',
    height: H,
    role: 'img',
    'aria-label': 'Столбчатая диаграмма по кейсам',
  });

  // grid + y labels
  const gridSteps = 4;
  for (let i = 0; i <= gridSteps; i++) {
    const v = (niceMax / gridSteps) * i;
    const y = padT + plotH - (v / niceMax) * plotH;
    root.append(svg('line', { class: 'chart-grid-line', x1: padL, y1: y, x2: W - padR, y2: y }));
    root.append(svg('text', {
      class: 'chart-axis-label', x: padL - 6, y: y + 4, 'text-anchor': 'end',
      text: formatTick(v, digits),
    }));
  }

  const n = items.length;
  const slot = plotW / n;
  const barW = Math.min(46, slot * 0.6);
  items.forEach((item, idx) => {
    const v = item.value || 0;
    const h = (v / niceMax) * plotH;
    const x = padL + slot * idx + (slot - barW) / 2;
    const y = padT + plotH - h;
    root.append(svg('rect', { x, y, width: barW, height: Math.max(h, v > 0 ? 1 : 0), rx: 2, fill: 'var(--chart-bar-b)' }));
    // value label above bar, clamped inside canvas
    root.append(svg('text', {
      class: 'chart-value-label',
      x: x + barW / 2,
      y: Math.max(y - 5, 12),
      'text-anchor': 'middle',
      text: formatTick(v, digits),
    }));
    // x label, rotated if long
    const cx = padL + slot * idx + slot / 2;
    const label = item.label.length > 12 ? item.label.slice(0, 11) + '…' : item.label;
    if (slot < 74) {
      root.append(svg('text', {
        class: 'chart-axis-label',
        x: cx, y: padT + plotH + 10,
        'text-anchor': 'start',
        transform: `rotate(32 ${cx} ${padT + plotH + 10})`,
        text: label,
      }));
    } else {
      root.append(svg('text', {
        class: 'chart-axis-label',
        x: cx, y: padT + plotH + 16,
        'text-anchor': 'middle',
        text: label,
      }));
    }
  });

  return root;
}

function niceCeil(v) {
  if (v <= 0) return 1;
  const exp = Math.floor(Math.log10(v));
  const base = Math.pow(10, exp);
  const frac = v / base;
  const nice = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 8, 10].find((s) => frac <= s) || 10;
  return nice * base;
}

function formatTick(v, digits) {
  if (Number.isInteger(v)) return String(Math.round(v));
  if (v >= 100) return v.toFixed(0);
  return v.toFixed(digits);
}

/* ---------- compare ---------- */

function completedRuns() {
  return state.runs
    .filter((r) => r.status === 'completed')
    .sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
}

function renderCompareSelectors() {
  const done = completedRuns();
  for (const id of ['cmp-base', 'cmp-cand']) {
    const sel = $(id);
    const prev = sel.value;
    sel.textContent = '';
    for (const r of done) {
      sel.append(el('option', { value: r.id, text: `${r.label} (${fmtDate(r.created_at)})` }));
    }
    if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
  }
  // defaults: two latest completed runs, base = older, cand = newer
  if (done.length >= 2 && !document.getElementById('cmp-base').dataset.userPicked) {
    $('cmp-base').value = done[1].id;
    $('cmp-cand').value = done[0].id;
  }
}

async function loadCompare() {
  const base = $('cmp-base').value;
  const cand = $('cmp-cand').value;
  const empty = $('cmp-empty');
  const content = $('cmp-content');
  if (!base || !cand) {
    empty.hidden = false;
    empty.textContent = 'Выберите два прогона для сравнения.';
    content.hidden = true;
    return;
  }
  try {
    const data = await API.get(`/api/compare?base=${encodeURIComponent(base)}&cand=${encodeURIComponent(cand)}`);
    state.compare = data;
    empty.hidden = true;
    content.hidden = false;
    renderCompare(data);
  } catch (e) {
    empty.hidden = false;
    empty.textContent = `Не удалось загрузить сравнение: ${e.message}`;
    content.hidden = true;
  }
}

function renderCompare(data) {
  const d = data.deltas;
  const grid = $('cmp-deltas');
  grid.textContent = '';

  // pass rate: higher is better
  grid.append(deltaCard('Pass Rate Δ',
    `${d.pass_rate_delta >= 0 ? '+' : ''}${fmt(d.pass_rate_delta * 100)} п.п.`,
    deltaClass(d.pass_rate_delta, true),
    `${pct(data.base_run.summary.pass_rate * 100)} -> ${pct(data.cand_run.summary.pass_rate * 100)}`,
  ));
  // ttft: lower is better
  grid.append(deltaCard('TTFT p50 Δ',
    `${d.ttft_p50_delta_ms >= 0 ? '+' : ''}${fmt(d.ttft_p50_delta_ms)} мс`,
    deltaClass(d.ttft_p50_delta_ms, false),
    `${fmt(data.base_run.summary.ttft_p50_ms)} -> ${fmt(data.cand_run.summary.ttft_p50_ms)} мс (${fmt(d.ttft_p50_pct)}%)`,
  ));
  // decode: higher is better
  grid.append(deltaCard('Decode p50 Δ',
    `${d.decode_tps_p50_delta >= 0 ? '+' : ''}${fmt(d.decode_tps_p50_delta)} tok/s`,
    deltaClass(d.decode_tps_p50_delta, true),
    `${fmt(data.base_run.summary.decode_tps_p50)} -> ${fmt(data.cand_run.summary.decode_tps_p50)} tok/s (${fmt(d.decode_tps_p50_pct)}%)`,
  ));

  renderCompareChart(data);
  renderCompareTable(data);
}

function pct(v) { return `${fmt(v)}%`; }

function deltaClass(delta, higherIsBetter) {
  if (Math.abs(delta) < 1e-9) return 'delta-flat';
  const good = higherIsBetter ? delta > 0 : delta < 0;
  return good ? 'delta-good' : 'delta-bad';
}

function deltaCard(label, value, cls, sub) {
  return el('div', { class: 'delta-card' },
    el('p', { class: 'delta-label', text: label }),
    el('p', { class: `delta-value ${cls}`, text: value }),
    el('p', { class: 'delta-sub', text: sub }),
  );
}

function renderCompareChart(data) {
  const holder = $('cmp-chart');
  holder.textContent = '';
  const bs = data.base_run.summary;
  const cs = data.cand_run.summary;
  const groups = [
    { name: 'TTFT p50, мс', a: bs.ttft_p50_ms, b: cs.ttft_p50_ms, digits: 0 },
    { name: 'TTFT p95, мс', a: bs.ttft_p95_ms, b: cs.ttft_p95_ms, digits: 0 },
    { name: 'Decode p50, tok/s', a: bs.decode_tps_p50, b: cs.decode_tps_p50, digits: 1 },
    { name: 'Decode p95, tok/s', a: bs.decode_tps_p95, b: cs.decode_tps_p95, digits: 1 },
  ];

  holder.append(el('div', { class: 'chart-legend' },
    el('span', { class: 'legend-item' },
      el('span', { class: 'legend-swatch', style: 'background: var(--chart-bar-a)' }),
      `A: ${data.base_run.label}`,
    ),
    el('span', { class: 'legend-item' },
      el('span', { class: 'legend-swatch', style: 'background: var(--chart-bar-b)' }),
      `B: ${data.cand_run.label}`,
    ),
  ));

  const W = 720;
  const H = 260;
  const padL = 48;
  const padR = 12;
  const padT = 24;
  const padB = 44;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const maxV = Math.max(1, ...groups.flatMap((g) => [g.a, g.b]));
  const niceMax = niceCeil(maxV / 4) * 4;

  const root = svg('svg', {
    viewBox: `0 0 ${W} ${H}`,
    width: '100%',
    height: H,
    role: 'img',
    'aria-label': 'Сравнение метрик Base и Candidate',
  });

  for (let i = 0; i <= 4; i++) {
    const v = (niceMax / 4) * i;
    const y = padT + plotH - (v / niceMax) * plotH;
    root.append(svg('line', { class: 'chart-grid-line', x1: padL, y1: y, x2: W - padR, y2: y }));
    root.append(svg('text', {
      class: 'chart-axis-label', x: padL - 6, y: y + 4, 'text-anchor': 'end',
      text: formatTick(v, 0),
    }));
  }

  const slot = plotW / groups.length;
  const barW = Math.min(44, slot * 0.28);
  const gap = 6;
  groups.forEach((g, idx) => {
    const cx = padL + slot * idx + slot / 2;
    const pairW = barW * 2 + gap;
    const xA = cx - pairW / 2;
    const xB = xA + barW + gap;
    const hA = (g.a / niceMax) * plotH;
    const hB = (g.b / niceMax) * plotH;
    const yA = padT + plotH - hA;
    const yB = padT + plotH - hB;

    root.append(svg('rect', { x: xA, y: yA, width: barW, height: Math.max(hA, g.a > 0 ? 1 : 0), rx: 2, fill: 'var(--chart-bar-a)' }));
    root.append(svg('rect', { x: xB, y: yB, width: barW, height: Math.max(hB, g.b > 0 ? 1 : 0), rx: 2, fill: 'var(--chart-bar-b)' }));

    // value labels above each bar; clamp to stay inside canvas
    root.append(svg('text', {
      class: 'chart-value-label', x: xA + barW / 2, y: Math.max(yA - 5, 12), 'text-anchor': 'middle',
      text: formatTick(g.a, g.digits),
    }));
    root.append(svg('text', {
      class: 'chart-value-label', x: xB + barW / 2, y: Math.max(yB - 5, 12), 'text-anchor': 'middle',
      text: formatTick(g.b, g.digits),
    }));

    root.append(svg('text', {
      class: 'chart-axis-label', x: cx, y: padT + plotH + 18, 'text-anchor': 'middle',
      text: g.name,
    }));
  });

  const scroll = el('div', { class: 'chart-scroll' }, root);
  holder.append(scroll);
}

function renderCompareTable(data) {
  const tbody = $('cmp-tbody');
  tbody.textContent = '';
  if (!data.cases.length) {
    tbody.append(el('tr', {}, el('td', { class: 'empty-cell', colspan: '9', text: 'В прогонах нет кейсов.' })));
    return;
  }
  for (const c of data.cases) {
    let verdict;
    if (c.regression) {
      verdict = el('span', { class: 'verdict verdict-bad', text: 'РЕГРЕССИЯ' });
    } else if (c.improvement) {
      verdict = el('span', { class: 'verdict verdict-good', text: 'УЛУЧШЕНИЕ' });
    } else {
      verdict = el('span', {
        class: 'verdict verdict-neutral',
        text: c.base_passed === c.cand_passed ? (c.base_passed ? 'оба прошли' : 'оба не прошли') : 'изменилось',
      });
    }
    const cellStatus = (st, passed) => el('span', {},
      statusBadge(st),
      el('span', { text: passed ? ' passed' : ' fail' }),
    );
    tbody.append(el('tr', {},
      el('td', {},
        el('div', { class: 'run-cell-main', text: c.case_id }),
        el('div', { class: 'run-cell-sub', text: c.case_name }),
      ),
      el('td', { text: c.category }),
      el('td', {}, cellStatus(c.base_status, c.base_passed)),
      el('td', {}, cellStatus(c.cand_status, c.cand_passed)),
      el('td', { class: 'num', text: fmt(c.base_ttft_ms) }),
      el('td', { class: 'num', text: fmt(c.cand_ttft_ms) }),
      el('td', { class: 'num', text: fmt(c.base_tps) }),
      el('td', { class: 'num', text: fmt(c.cand_tps) }),
      el('td', {}, verdict),
    ));
  }
}

/* ---------- suites ---------- */

function renderSuites() {
  const holder = $('suites-list');
  holder.textContent = '';
  if (!state.suites.length) {
    holder.append(el('p', { class: 'empty', text: 'Сьютов пока нет. Создайте первый сьют в форме ниже.' }));
    return;
  }
  for (const s of state.suites) {
    holder.append(el('div', { class: 'suite-item' },
      el('div', {},
        el('p', { class: 'suite-name', text: s.name }),
        el('p', { class: 'suite-meta', text: `${s.cases.length} кейс(ов) · создан ${fmtDate(s.created_at)}` }),
        s.description ? el('p', { class: 'suite-meta', text: s.description }) : null,
      ),
      el('button', {
        class: 'btn btn-small btn-danger', type: 'button', text: 'Удалить',
        onclick: () => deleteSuite(s.id),
      }),
    ));
  }
}

async function deleteSuite(id) {
  if (!confirm('Удалить сьют? Действие необратимо.')) return;
  try {
    await API.del(`/api/suites/${encodeURIComponent(id)}`);
    await loadSuites();
  } catch (e) {
    setApiError(`Не удалось удалить сьют: ${e.message}`);
  }
}

function addCaseRow() {
  const holder = $('suite-cases');
  const idx = holder.children.length + 1;
  const row = el('div', { class: 'case-row' },
    el('div', { class: 'case-row-head' },
      el('span', { text: `Кейс ${idx}` }),
      el('button', {
        class: 'btn btn-small btn-danger', type: 'button', text: 'Убрать',
        onclick: () => { row.remove(); renumberCases(); },
      }),
    ),
    el('div', { class: 'field-row' },
      caseField('id', 'ID кейса', 'например: go_add', 'text'),
      caseField('name', 'Название', 'по умолчанию = ID', 'text'),
    ),
    el('div', { class: 'field-row' },
      caseField('category', 'Категория', 'general', 'text'),
      caseField('max_tokens', 'max_tokens', '256', 'number'),
    ),
    el('label', { class: 'field' },
      el('span', { text: 'Prompt' }),
      el('textarea', { rows: '2', 'data-f': 'prompt', placeholder: 'Текст промпта для модели' }),
    ),
    el('div', { class: 'field-row' },
      caseField('system_prompt', 'System prompt', 'необязательно', 'text'),
      caseField('expected_substrings', 'Ожидаемые подстроки', 'через запятую', 'text'),
    ),
  );
  // textarea needs styling + value access
  const ta = row.querySelector('textarea');
  ta.style.cssText = 'font: inherit; width: 100%; border: 1px solid var(--border); border-radius: 6px; background: var(--surface); color: var(--text); padding: 6px 10px; resize: vertical;';
  holder.append(row);
}

function caseField(key, label, placeholder, type) {
  return el('label', { class: 'field' },
    el('span', { text: label }),
    el('input', { type, placeholder, 'data-f': key }),
  );
}

function renumberCases() {
  [...$('suite-cases').children].forEach((row, i) => {
    row.querySelector('.case-row-head span').textContent = `Кейс ${i + 1}`;
  });
}

function collectSuiteForm() {
  const name = $('suite-name').value.trim();
  const description = $('suite-description').value.trim();
  const cases = [...$('suite-cases').children].map((row) => {
    const get = (f) => {
      const node = row.querySelector(`[data-f="${f}"]`);
      return node ? node.value.trim() : '';
    };
    return {
      id: get('id'),
      name: get('name'),
      category: get('category'),
      prompt: get('prompt'),
      system_prompt: get('system_prompt'),
      max_tokens: get('max_tokens') ? Number(get('max_tokens')) : 256,
      expected_substrings: get('expected_substrings')
        ? get('expected_substrings').split(',').map((s) => s.trim()).filter(Boolean)
        : [],
    };
  });
  return { name, description, cases };
}

async function submitSuite(ev) {
  ev.preventDefault();
  const msg = $('suite-form-msg');
  const data = collectSuiteForm();
  if (!data.name) return showFormMsg(msg, 'Укажите название сьюта.', true);
  if (!data.cases.length || data.cases.some((c) => !c.id || !c.prompt)) {
    return showFormMsg(msg, 'У каждого кейса должны быть заполнены ID и prompt.', true);
  }
  try {
    await API.post('/api/suites', data);
    showFormMsg(msg, `Сьют «${data.name}» создан.`, false);
    $('suite-form').reset();
    $('suite-cases').textContent = '';
    addCaseRow();
    await loadSuites();
  } catch (e) {
    showFormMsg(msg, `Ошибка: ${e.message}`, true);
  }
}

function showFormMsg(node, text, isErr) {
  node.hidden = false;
  node.textContent = text;
  node.className = `form-msg ${isErr ? 'form-msg-msg-err' : 'form-msg-msg-ok'}`;
}

/* ---------- run launch + polling ---------- */

async function submitRun(ev) {
  ev.preventDefault();
  const msg = $('run-form-msg');
  const suiteId = $('run-suite').value;
  const label = $('run-label').value.trim();
  const baseUrl = $('run-base-url').value.trim();
  const model = $('run-model').value.trim();
  if (!suiteId) return showFormMsg(msg, 'Выберите сьют.', true);
  if (!label) return showFormMsg(msg, 'Укажите метку прогона.', true);
  if (!/^https?:\/\//.test(baseUrl)) return showFormMsg(msg, 'Base URL должен начинаться с http:// или https://', true);
  if (!model) return showFormMsg(msg, 'Укажите модель.', true);

  const body = {
    suite_id: suiteId,
    label,
    base_url: baseUrl,
    model,
    temperature: Number($('run-temperature').value),
    min_p: Number($('run-min-p').value),
    concurrency: Number($('run-concurrency').value),
    timeout_sec: Number($('run-timeout').value),
  };
  try {
    const run = await API.post('/api/runs', body);
    showFormMsg(msg, `Прогон «${run.label}» создан, статус: ${run.status}.`, false);
    startPolling(run.id);
    await loadRuns();
  } catch (e) {
    showFormMsg(msg, `Ошибка запуска: ${e.message}`, true);
  }
}

function startPolling(runId) {
  if (state.pollTimer) clearInterval(state.pollTimer);
  const panel = $('run-progress');
  panel.hidden = false;
  const tick = async () => {
    let run;
    try {
      run = await API.get(`/api/runs/${encodeURIComponent(runId)}`);
    } catch (e) {
      $('run-progress-text').textContent = `Опрос остановлен: ${e.message}`;
      clearInterval(state.pollTimer);
      state.pollTimer = null;
      return;
    }
    const total = run.summary?.total_cases || 0;
    const done = (run.results || []).length;
    const pctDone = total ? Math.round((done / total) * 100) : 0;
    $('progress-fill').style.width = `${pctDone}%`;
    $('progress-track').setAttribute('aria-valuenow', String(pctDone));
    $('run-progress-text').textContent =
      `Прогон «${run.label}»: статус ${run.status}, кейсов завершено ${done}/${total}.`;
    if (run.status !== 'running' && run.status !== 'queued') {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
      $('run-progress-text').textContent =
        `Прогон «${run.label}» завершён: статус ${run.status}, кейсов ${done}/${total}.`;
      await loadRuns();
    }
  };
  tick();
  state.pollTimer = setInterval(tick, 1000);
}

/* ---------- data loading ---------- */

async function loadRuns() {
  try {
    const data = await API.get('/api/runs');
    state.runs = data.runs || [];
    setApiError(null);
  } catch (e) {
    setApiError(`API недоступен: ${e.message}`);
    return;
  }
  renderKpis();
  renderRunsTable();
  renderCompareSelectors();
}

async function loadSuites() {
  try {
    const data = await API.get('/api/suites');
    state.suites = data.suites || [];
  } catch (e) {
    setApiError(`API недоступен: ${e.message}`);
    return;
  }
  renderSuites();
  renderSuiteSelects();
}

/* ---------- init ---------- */

function init() {
  initTheme();
  showTab(activeTab());

  $('filter-suite').addEventListener('change', renderRunsTable);
  $('filter-status').addEventListener('change', renderRunsTable);
  $('cmp-refresh').addEventListener('click', loadCompare);
  $('cmp-base').addEventListener('change', () => { $('cmp-base').dataset.userPicked = '1'; loadCompare(); });
  $('cmp-cand').addEventListener('change', () => { $('cmp-cand').dataset.userPicked = '1'; loadCompare(); });
  $('api-retry').addEventListener('click', () => { loadRuns(); loadSuites(); checkHealth(); });
  $('modal-close').addEventListener('click', closeInspector);
  $('modal-backdrop').addEventListener('click', (ev) => {
    if (ev.target === $('modal-backdrop')) closeInspector();
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape' && !$('modal-backdrop').hidden) closeInspector();
  });

  $('suite-add-case').addEventListener('click', addCaseRow);
  $('suite-form').addEventListener('submit', submitSuite);
  $('run-form').addEventListener('submit', submitRun);
  addCaseRow();

  checkHealth();
  loadRuns().then(() => {
    // populate compare with the two latest completed runs and render immediately
    renderCompareSelectors();
    if ($('cmp-base').value && $('cmp-cand').value) loadCompare();
    // deep link for the run inspector: ?inspect=<run_id>
    const inspectId = new URLSearchParams(location.search).get('inspect');
    if (inspectId) openInspector(inspectId);
  });
  loadSuites();
}

document.addEventListener('DOMContentLoaded', init);