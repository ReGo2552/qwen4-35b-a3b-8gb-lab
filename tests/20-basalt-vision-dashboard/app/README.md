# Basalt Telemetry Explorer

Автономный офлайн-дашборд по реальном замерам `bench-daily-*.json`
(Qwen4-35B-A3B-Basalt, RTX 8GB): 14 живых профилей драфтеров + заметка про упавший
`bench-daily-dmtp.json`. Без CDN — все графики рисуются кодом (SVG).

## Запуск

```bash
cd test20-vision-dashboard
python3 -m http.server 8000
# открыть http://localhost:8000/index.html
# светлая тема сразу: http://localhost:8000/index.html?theme=light
```

Можно открыть и `index.html` напрямую с диска (file://) — внешних зависимостей нет.

## Пересборка данных

```bash
python3 build_data.py   # парсит /mnt/e/Dev/Projects/llm/qwen4-35b-a3b-8gb-lab/data/bench-daily-*.json -> data.js
```

Все инварианты (32K/97K/227K промпты, кэш на return, диапазоны RAM/времени,
14 профилей + 1 упавший) проверяются `assert`-ами внутри `build_data.py`.

## Состав

- `index.html`, `styles.css`, `app.js` — интерфейс (тёмная/светлая тема, фильтр
  по драфтеру MTP / DFlash 2 / DMTP, 4 KPI-карточки, 3 графика, сортируемая таблица).
- `data.js` — сгенерированные метрики (старт, RAM, время 5 ходов LoRA/база,
  TTFT 32K, PNG TTFT, кэш return, deep 97K / stretch 227K).
- `build_data.py` — генератор `data.js`.
- `shots/v1_*.png`, `shots/v2_*.png` — кадры Vision-QA (до/после).
- `VISUAL_QA.md` — разбор дефектов v1 и проверок v2.
- `mobile_shell.html` — iframe-шелл 390px для честных мобильных скриншотов
  (headless Chromium не даёт окно уже 500px).