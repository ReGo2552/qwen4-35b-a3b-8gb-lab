import { getJSON } from './api.js';
import { hBarChart, heatMatrix } from './chart.js';

const APPROACH_NAMES = { persistence: 'Наивный (persistence)', linear: 'Линейный (Ridge)', lightgbm: 'LightGBM' };
let overview = null;
let horizon = 6, mode = 'reg';

export async function initOverview() {
  overview = await getJSON('/api/overview');
  renderCards();
  renderMetrics();
  hBarChart(document.getElementById('importance-chart'),
    overview.feature_importance.map(f => ({ label: f.feature, value: f.gain })),
    { tip: it => `gain: ${it.value}<br>доля: ${(it.share * 100).toFixed(1)}%` });
  wireSeg('metric-horizon', h => { horizon = +h.dataset.h; renderMetrics(); });
  wireSeg('metric-mode', b => { mode = b.dataset.m; renderMetrics(); });
  window.addEventListener('resize', () => {
    hBarChart(document.getElementById('importance-chart'),
      overview.feature_importance.map(f => ({ label: f.feature, value: f.gain })),
      { tip: it => `gain: ${it.value}` });
    renderMetrics();
  });
}

function wireSeg(id, cb) {
  const seg = document.getElementById(id);
  seg.addEventListener('click', e => {
    const btn = e.target.closest('button');
    if (!btn) return;
    seg.querySelectorAll('button').forEach(b => b.classList.toggle('active', b === btn));
    cb(btn);
  });
}

function renderCards() {
  const box = document.getElementById('city-cards');
  box.innerHTML = '';
  for (const [cid, c] of Object.entries(overview.city_summaries)) {
    const s = c.summary;
    const tag = s.share_hours_pm25_ge_25 > 0.08 ? ['bad', 'часто НМУ']
      : s.share_hours_pm25_ge_25 > 0.04 ? ['warn', 'умеренно'] : ['ok', 'реже'];
    box.insertAdjacentHTML('beforeend', `
      <div class="card">
        <h3>${c.name_ru} <span class="tag ${tag[0]}">${tag[1]}</span></h3>
        <div class="big">${s.pm2_5_median} <span style="font-size:13px;color:var(--muted)">мкг/м³ медиана PM2.5</span></div>
        <div class="row"><span>Доля часов PM2.5 ≥ 25</span><b>${(s.share_hours_pm25_ge_25 * 100).toFixed(1)}%</b></div>
        <div class="row"><span>Часов PM2.5 ≥ 35</span><b>${s.hours_pm25_ge_35.toLocaleString('ru')}</b></div>
        <div class="row"><span>Максимум PM2.5</span><b>${s.pm2_5_max}</b></div>
        <div class="row"><span>Ср. температура</span><b>${s.mean_temp} °C</b></div>
        <div class="sub">p90: ${s.pm2_5_p90} · p95: ${s.pm2_5_p95} мкг/м³</div>
      </div>`);
  }
}

function renderMetrics() {
  const box = document.getElementById('metrics-table');
  const data = overview.metrics_2026[mode === 'reg' ? `reg${horizon}` : `nmu${horizon}`];
  let html = '';
  if (mode === 'reg') {
    html = table(['Подход', 'MAE', 'RMSE', 'R²'],
      Object.keys(data.overall).map(k => [APPROACH_NAMES[k] || k,
        data.overall[k].mae, data.overall[k].rmse, data.overall[k].r2]), 1);
  } else {
    html = table(['Подход', 'ROC-AUC', 'PR-AUC', 'F1', 'Precision', 'Recall', 'Порог'],
      Object.keys(data.overall).map(k => [APPROACH_NAMES[k] || k,
        data.overall[k].roc_auc, data.overall[k].pr_auc, data.overall[k].f1,
        data.overall[k].precision, data.overall[k].recall, data.overall[k].threshold]), 3);
  }
  box.innerHTML = `<table>${html}</table>` + renderCityTable(data);

  const note = document.getElementById('metrics-note');
  if (mode === 'reg') {
    const l = data.overall.lightgbm.mae, p = data.overall.persistence.mae, lin = data.overall.linear.mae;
    note.textContent = `LightGBM снижает MAE на ${((p - l) / p * 100).toFixed(1)}% против наивного базлайна ` +
      `и на ${((lin - l) / lin * 100).toFixed(1)}% против линейного. Подсветки Best — минимальный MAE/F1.`;
  } else {
    note.textContent = `Порог вероятности НМУ подобран на валидации 2025 (не на тесте). ` +
      `Строки по городам показывают MAE/F1 каждого подхода для этого города.`;
  }
  const h6 = overview.metrics_2026[`nmu${horizon}`];
  const lgbKey = Object.keys(h6.overall).includes('lightgbm') ? 'lightgbm' : Object.keys(h6.overall)[0];
  heatMatrix(document.getElementById('cm-chart'),
    [['TN', 'FP'], ['FN', 'TP']], h6.overall[lgbKey].confusion_matrix,
    `LightGBM · риск НМУ на +${horizon} ч (тест 2026)`);
  const cm = h6.overall[lgbKey].confusion_matrix;
  document.getElementById('cm-note').textContent =
    `TN=${cm[0][0]}, FP=${cm[0][1]}, FN=${cm[1][0]}, TP=${cm[1][1]} — пропущенных часов НМУ (FN): ${cm[1][0]}.`;
}

function renderCityTable(data) {
  const cities = Object.keys(overview.city_index).sort((a, b) =>
    overview.city_index[a] - overview.city_index[b]);
  const metric = mode === 'reg' ? 'mae' : 'f1';
  const label = mode === 'reg' ? 'MAE' : 'F1';
  const approaches = Object.keys(data.overall);
  let html = `<div class="sub-title">По городам · ${label} (лучший в строке — зелёным)</div>` +
    `<table><tr><th>Город</th>${approaches.map(a => `<th>${APPROACH_NAMES[a] || a}</th>`).join('')}</tr>`;
  for (const cid of cities) {
    const rows = data.by_city[cid];
    const best = approaches.reduce((a, k) => rows[k][metric] <= rows[a][metric] ? k : a, approaches[0]);
    html += `<tr><td>${overview.city_profiles[cid].name_ru}</td>` +
      approaches.map(k => `<td class="num${k === best ? ' best' : ''}">${rows[k][metric]}</td>`).join('') +
      '</tr>';
  }
  return html + '</table>';
}

function table(headers, rows, bestCol = -1) {
  let html = `<tr>${headers.map(h => `<th>${h}</th>`).join('')}</tr>`;
  for (const r of rows) {
    const best = bestCol >= 0 ? r[bestCol] === Math.min(...rows.map(x => x[bestCol])) : false;
    html += `<tr><td>${r[0]}</td>` +
      r.slice(1).map((v, i) => `<td class="num${best && i === bestCol - 1 ? ' best' : ''}">${v}</td>`).join('') +
      '</tr>';
  }
  return html;
}