import { getJSON, fillCitySelect } from './api.js';
import { lineChart } from './chart.js';

const PRESETS = {
  winter: ['2026-01-01', '2026-02-28'],
  spring: ['2026-03-01', '2026-05-31'],
  summer: ['2026-06-01', '2026-08-31'],
  autumn: ['2026-09-01', '2026-11-30'],
  all: ['2026-01-01', '2026-11-30'],
};

let city = 'kemerovo', horizon = 6, preset = 'winter';
let lastPoints = null;

export async function initBacktest() {
  const citySel = document.getElementById('bt-city');
  fillCitySelect(citySel, ['kemerovo', 'novokuznetsk', 'prokopyevsk', 'belovo']);
  citySel.value = city;
  citySel.addEventListener('change', () => { city = citySel.value; load(); });
  wireSeg('bt-horizon', b => { horizon = +b.dataset.h; draw(); });
  wireSeg('bt-preset', b => { preset = b.dataset.p; load(); });
  window.addEventListener('resize', () => lastPoints && draw());
  await load();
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

async function load() {
  const [from, to] = PRESETS[preset];
  const span = (new Date(to) - new Date(from)) / 864e5;
  const step = span > 120 ? 24 : span > 40 ? 6 : 1;
  const data = await getJSON(`/api/backtest?city=${city}&from=${from}&to=${to}&step=${step}`);
  lastPoints = data.points;
  draw();
}

function draw() {
  const pts = lastPoints;
  if (!pts || !pts.length) return;
  const predKey = horizon === 6 ? 'pred_6h' : 'pred_24h';
  const actKey = horizon === 6 ? 'actual_6h' : 'actual_24h';
  const series = [
    { name: `Факт PM2.5 (+${horizon}ч)`, color: '#dbe4ee', width: 1.4, points: pts.map(p => [Date.parse(p.time), p[actKey]]) },
    { name: `Прогноз LightGBM +${horizon}ч`, color: '#4cc9f0', width: 1.8, points: pts.map(p => [Date.parse(p.time), p[predKey]]) },
    { name: 'Наивный базлайн (сейчас)', color: '#9d8df1', dash: [5, 4], width: 1.2, points: pts.map(p => [Date.parse(p.time), p.naive]) },
  ];
  lineChart(document.getElementById('bt-chart'), {
    series,
    threshold: { y: 25, label: 'порог НМУ 25 мкг/м³' },
    hoverExtra: t => {
      const p = pts.reduce((a, q) => Math.abs(Date.parse(q.time) - t) < Math.abs(Date.parse(a.time) - t) ? q : a);
      return `<br>Температура: ${p.temp} °C<br>Ветер: ${p.wind_speed} м/с<br>Вероятность НМУ +6ч: ${(p.prob_nmu_6h * 100).toFixed(0)}%`;
    },
  });
  const mae = key => {
    let s = 0;
    for (const p of pts) s += Math.abs(p[key] - p[actKey]);
    return s / pts.length;
  };
  const lMae = mae(predKey), nMae = mae('naive');
  const gain = nMae > 0 ? ((nMae - lMae) / nMae * 100).toFixed(1) : '0.0';
  document.getElementById('bt-stats').textContent =
    `Точек: ${pts.length}. Локальная MAE за период (против факта +${horizon}ч): LightGBM ${lMae.toFixed(2)} против ` +
    `наивного базлайна ${nMae.toFixed(2)} мкг/м³ (выигрыш ${gain}%). ` +
    `Красный пунктир — порог НМУ 25 мкг/м³.`;
}