import { initOverview } from './overview.js';
import { initEda } from './eda.js';
import { initBacktest } from './backtest.js';
import { initSimulator } from './simulator.js';

const tabs = {
  overview: { init: initOverview, done: false },
  eda: { init: initEda, done: false },
  backtest: { init: initBacktest, done: false },
  simulator: { init: initSimulator, done: false },
};

function showError(msg) {
  const el = document.getElementById('global-error');
  el.textContent = msg;
  el.classList.remove('hidden');
  setTimeout(() => el.classList.add('hidden'), 8000);
}

async function activate(name) {
  document.querySelectorAll('nav button').forEach(b =>
    b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.tab').forEach(s =>
    s.classList.toggle('active', s.id === `tab-${name}`));
  const t = tabs[name];
  if (t.done) return;
  try {
    await t.init();
    t.done = true;
  } catch (err) {
    showError(`Раздел «${name}»: ${err.message}`);
  }
}

document.getElementById('tabs').addEventListener('click', e => {
  const btn = e.target.closest('button');
  if (btn) activate(btn.dataset.tab);
});

activate('overview');