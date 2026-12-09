import { postJSON, fillCitySelect } from './api.js';
import { hBarChart } from './chart.js';

const SLIDERS = [
  { key: 'pm25_now', label: 'PM2.5 сейчас', min: 0, max: 300, step: 1, unit: ' мкг/м³' },
  { key: 'pm25_delta_6h', label: 'Изменение PM2.5 за 6 ч', min: -60, max: 80, step: 1, unit: ' мкг/м³' },
  { key: 'temperature_c', label: 'Температура', min: -45, max: 35, step: 0.5, unit: ' °C' },
  { key: 'wind_speed_ms', label: 'Скорость ветра', min: 0, max: 25, step: 0.1, unit: ' м/с' },
  { key: 'wind_dir_deg', label: 'Направление ветра', min: 0, max: 359, step: 1, unit: '°' },
  { key: 'pressure_hpa', label: 'Давление', min: 980, max: 1060, step: 0.5, unit: ' гПа' },
  { key: 'humidity_pct', label: 'Влажность', min: 20, max: 100, step: 1, unit: '%' },
  { key: 'month', label: 'Месяц', min: 1, max: 12, step: 1, unit: '' },
  { key: 'hour', label: 'Час суток', min: 0, max: 23, step: 1, unit: ':00' },
];

const PRESETS = [
  { name: 'Морозный штиль −28 °C в Кемерово', v: { city: 'kemerovo', pm25_now: 68, pm25_delta_6h: 12, pm10_now: 130, temperature_c: -28, wind_speed_ms: 0.7, wind_dir_deg: 195, pressure_hpa: 1033, humidity_pct: 96, month: 1, hour: 5 } },
  { name: 'Зимний смог в Новокузнецке', v: { city: 'novokuznetsk', pm25_now: 42, pm25_delta_6h: 6, pm10_now: 85, temperature_c: -14, wind_speed_ms: 1.8, wind_dir_deg: 210, pressure_hpa: 1024, humidity_pct: 88, month: 12, hour: 22 } },
  { name: 'Сильный юго-западный ветер 10 м/с', v: { city: 'kemerovo', pm25_now: 12, pm25_delta_6h: -8, pm10_now: 25, temperature_c: 4, wind_speed_ms: 10, wind_dir_deg: 225, pressure_hpa: 1006, humidity_pct: 72, month: 10, hour: 14 } },
  { name: 'Тёплый летний день', v: { city: 'belovo', pm25_now: 8, pm25_delta_6h: -2, pm10_now: 18, temperature_c: 26, wind_speed_ms: 3.5, wind_dir_deg: 300, pressure_hpa: 1012, humidity_pct: 55, month: 7, hour: 15 } },
];

const MONTHS = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
let state = null;
let debounceTimer = null;

export async function initSimulator() {
  const citySel = document.getElementById('sim-city');
  fillCitySelect(citySel, ['kemerovo', 'novokuznetsk', 'prokopyevsk', 'belovo']);
  state = { ...PRESETS[0].v };
  citySel.value = state.city;
  citySel.addEventListener('change', () => { state.city = citySel.value; schedulePredict(); });

  const box = document.getElementById('sim-sliders');
  box.innerHTML = SLIDERS.map(s => `
    <div class="slider-row">
      <label for="sl-${s.key}">${s.label}<output id="out-${s.key}"></output></label>
      <input type="range" id="sl-${s.key}" min="${s.min}" max="${s.max}" step="${s.step}" data-key="${s.key}">
    </div>`).join('');
  box.addEventListener('input', e => {
    const key = e.target.dataset.key;
    if (!key) return;
    state[key] = +e.target.value;
    schedulePredict();
  });

  const presetsBox = document.getElementById('sim-presets');
  presetsBox.innerHTML = PRESETS.map((p, i) => `<button data-i="${i}">${p.name}</button>`).join('');
  presetsBox.addEventListener('click', e => {
    const btn = e.target.closest('button');
    if (!btn) return;
    state = { ...PRESETS[+btn.dataset.i].v };
    citySel.value = state.city;
    syncSliders();
    schedulePredict();
  });

  syncSliders();
  window.addEventListener('resize', () => drawArrow());
  await predict();
}

function syncSliders() {
  for (const s of SLIDERS) {
    const el = document.getElementById(`sl-${s.key}`);
    el.value = state[s.key];
    updateOutput(s);
  }
  drawArrow();
}

function updateOutput(s) {
  let v = state[s.key];
  if (s.key === 'month') v = MONTHS[v - 1];
  document.getElementById(`out-${s.key}`).textContent = `${v}${s.unit}`;
}

function schedulePredict() {
  for (const s of SLIDERS) updateOutput(s);
  drawArrow();
  clearTimeout(debounceTimer);
  debounceTimer = setTimeout(predict, 180);
}

const DIRS = ['С', 'ССВ', 'СВ', 'ВСВ', 'В', 'ВЮВ', 'ЮВ', 'ЮЮВ', 'Ю', 'ЮЮЗ', 'ЮЗ', 'ЗЮЗ', 'З', 'ЗСЗ', 'СЗ', 'ССЗ'];
const dirName = deg => DIRS[Math.round(deg / 22.5) % 16];

function drawArrow() {
  const cv = document.getElementById('wind-arrow');
  const dpr = window.devicePixelRatio || 1;
  cv.width = 120 * dpr; cv.height = 120 * dpr;
  const ctx = cv.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, 120, 120);
  ctx.strokeStyle = '#263242';
  ctx.beginPath(); ctx.arc(60, 60, 50, 0, 2 * Math.PI); ctx.stroke();
  ctx.fillStyle = '#8296ab'; ctx.font = '10px sans-serif'; ctx.textAlign = 'center';
  ctx.fillText('С', 60, 12); ctx.fillText('Ю', 60, 116);
  ctx.fillText('З', 8, 63); ctx.fillText('В', 112, 63);
  // Стрелка показывает, КУДА дует ветер (направление + 180°).
  const a = (state.wind_dir_deg + 180 - 90) * Math.PI / 180;
  ctx.save();
  ctx.translate(60, 60); ctx.rotate(a);
  ctx.strokeStyle = '#4cc9f0'; ctx.fillStyle = '#4cc9f0'; ctx.lineWidth = 3;
  ctx.beginPath(); ctx.moveTo(-32, 0); ctx.lineTo(28, 0); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(38, 0); ctx.lineTo(22, -8); ctx.lineTo(22, 8); ctx.closePath(); ctx.fill();
  ctx.restore();
  document.getElementById('wind-label').textContent =
    `Ветер ${state.wind_speed_ms} м/с, ${dirName(state.wind_dir_deg)} (откуда)`;
}

async function predict() {
  const box = document.getElementById('sim-result');
  try {
    const r = await postJSON('/api/predict', { ...state, pm10_now: state.pm10_now ?? Math.round(state.pm25_now * 1.9 + 10) });
    const p = r.prediction;
    const statusClass = r.risk_status === 'Чисто' ? 'ok' : r.risk_status === 'Умеренно' ? 'warn' : 'bad';
    box.innerHTML = `
      <div>Прогноз PM2.5 через 6 ч</div>
      <div class="big-num">${p.pred_pm25_6h.toFixed(1)} <span style="font-size:14px;color:var(--muted)">мкг/м³</span></div>
      <div class="prob-row">
        <div>через 24 ч<b>${p.pred_pm25_24h.toFixed(1)}</b></div>
        <div>Риск НМУ +6ч<b>${(p.prob_nmu_6h * 100).toFixed(0)}%</b></div>
        <div>Риск НМУ +24ч<b>${(p.prob_nmu_24h * 100).toFixed(0)}%</b></div>
      </div>
      <div class="status"><span class="tag ${statusClass}">${r.risk_status}</span></div>`;
    hBarChart(document.getElementById('sim-factors'),
      r.factors.map(f => ({
        label: f.label, value: f.effect,
        color: f.effect >= 0 ? '#ef476f' : '#3ddc97',
      })),
      { zeroCenter: true, tip: it => `${it.label}: ${it.value >= 0 ? '+' : ''}${it.value.toFixed(2)} мкг/м³ к прогнозу +6ч` });
  } catch (err) {
    box.innerHTML = `<p class="note" style="color:var(--bad)">Ошибка: ${err.message}</p>`;
  }
}