import { getJSON, fillCitySelect } from './api.js';
import { lineChart, polarRose } from './chart.js';

let city = 'kemerovo';
let cache = null;

export async function initEda() {
  const sel = document.getElementById('eda-city');
  fillCitySelect(sel, ['kemerovo', 'novokuznetsk', 'prokopyevsk', 'belovo']);
  sel.value = city;
  sel.addEventListener('change', () => { city = sel.value; load(); });
  window.addEventListener('resize', () => cache && renderCharts(cache));
  await load();
}

async function load() {
  cache = await getJSON(`/api/eda?city=${city}`);
  renderCards(cache);
  renderCharts(cache);
  renderEpisodes(cache);
  const calm = cache.wind_rose.calm;
  document.getElementById('rose-calm').textContent =
    `Штиль (< ${cache.wind_rose.calm_speed_threshold} м/с): ${calm.hours.toLocaleString('ru')} часов, ` +
    `средний PM2.5 ${calm.mean_pm2_5 ?? '—'} мкг/м³, p90 ${calm.p90_pm2_5 ?? '—'} мкг/м³.`;
}

function renderCards(d) {
  const s = d.summary;
  document.getElementById('eda-summary').innerHTML = `
    <div class="card"><div class="sub">Медиана PM2.5</div><div class="big">${s.pm2_5_median}</div></div>
    <div class="card"><div class="sub">P90 / P95</div><div class="big">${s.pm2_5_p90} / ${s.pm2_5_p95}</div></div>
    <div class="card"><div class="sub">Часов ≥ 25 мкг/м³</div><div class="big">${(s.share_hours_pm25_ge_25 * 100).toFixed(1)}%</div></div>
    <div class="card"><div class="sub">Часов ≥ 35 мкг/м³</div><div class="big">${s.hours_pm25_ge_35.toLocaleString('ru')}</div></div>
    <div class="card"><div class="sub">Ср. ветер</div><div class="big">${s.mean_wind} м/с</div></div>`;
}

const MONTHS_FULL = ['Янв', 'Фев', 'Мар', 'Апр', 'Май', 'Июн', 'Июл', 'Авг', 'Сен', 'Окт', 'Ноя', 'Дек'];

function renderCharts(d) {
  polarRose(document.getElementById('rose-chart'), d.wind_rose.sectors);
  const season = d.seasonality;
  lineChart(document.getElementById('season-chart'), {
    series: [
      { name: 'средний PM2.5', color: '#4cc9f0', width: 2, points: season.months.map((m, i) => [m, season.pm2_5_mean[i]]) },
      { name: 'P90 PM2.5', color: '#ffb703', dash: [5, 4], points: season.months.map((m, i) => [m, season.pm2_5_p90[i]]) },
      { name: 't, °C (справа)', color: '#3ddc97', right: true, points: season.months.map((m, i) => [m, season.temp_mean[i]]) },
    ],
    xTicks: season.months,
    xFormat: m => MONTHS_FULL[m - 1],
    threshold: { y: 25, label: 'НМУ 25' },
    hoverExtra: t => {
      const i = Math.round(t) - 1;
      return i >= 0 && i < 12 ? `<br>Температура: ${season.temp_mean[i]} °C` : '';
    },
  });
  const diurnal = d.diurnal;
  lineChart(document.getElementById('diurnal-chart'), {
    series: [
      { name: 'средний PM2.5', color: '#4cc9f0', width: 2, points: diurnal.hours.map(h => [h, diurnal.pm2_5_mean[h]]) },
      { name: 'P90 PM2.5', color: '#ffb703', dash: [5, 4], points: diurnal.hours.map(h => [h, diurnal.pm2_5_p90[h]]) },
    ],
    xTicks: [0, 4, 8, 12, 16, 20],
    xFormat: h => `${String(h).padStart(2, '0')}:00`,
    threshold: { y: 25, label: 'НМУ 25' },
  });
}

const DIRS = ['С', 'ССВ', 'СВ', 'ВСВ', 'В', 'ВЮВ', 'ЮВ', 'ЮЮВ', 'Ю', 'ЮЮЗ', 'ЮЗ', 'ЗЮЗ', 'З', 'ЗСЗ', 'СЗ', 'ССЗ'];
const dirName = deg => DIRS[Math.round(deg / 22.5) % 16];

function renderEpisodes(d) {
  const rows = d.top_episodes.map((e, i) => `
    <tr><td>${i + 1}</td><td>${e.peak_time}</td><td class="num">${e.pm2_5_peak}</td>
    <td class="num">${e.hours}</td><td class="num">${e.temperature_c}</td>
    <td class="num">${e.wind_speed_ms}</td><td>${dirName(e.wind_dir)}</td>
    <td class="num">${e.pressure_hpa}</td></tr>`).join('');
  document.getElementById('episodes-table').innerHTML = `
    <table><tr><th>#</th><th>Пик PM2.5</th><th>PM2.5, мкг/м³</th><th>Длительность, ч</th>
    <th>t, °C</th><th>Ветер, м/с</th><th>Направление</th><th>Давление, гПа</th></tr>${rows}</table>`;
}