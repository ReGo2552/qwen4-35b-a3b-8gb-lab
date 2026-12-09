// Тонкая обёртка над fetch: JSON-запросы к локальному API.
export async function getJSON(url) {
  const res = await fetch(url);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error || `HTTP ${res.status}`);
  }
  return res.json();
}

export async function postJSON(url, payload) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`);
  return body;
}

export const CITY_NAMES = {
  kemerovo: 'Кемерово', novokuznetsk: 'Новокузнецк',
  prokopyevsk: 'Прокопьевск', belovo: 'Белово',
};

export function fillCitySelect(sel, cities) {
  sel.innerHTML = '';
  for (const id of cities) {
    const opt = document.createElement('option');
    opt.value = id;
    opt.textContent = CITY_NAMES[id] || id;
    sel.appendChild(opt);
  }
}