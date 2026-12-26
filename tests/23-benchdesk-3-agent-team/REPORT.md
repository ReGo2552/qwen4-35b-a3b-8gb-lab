# Тест 23: Команда из 3 параллельных агентов на одной RTX 5060 8 GB (BenchDesk)

В [Тесте 22](../22-multi-agent-8gb/REPORT.md) мы замерили предел слотов Basalt на 8 ГБ VRAM и получили оптимум `3-4` параллельных агента. Этот тест проверяет схему на живой практической разработке: три независимые сессии `pi 1.9.0` одновременно собрали веб-приложение `BenchDesk` (локальный стенд для A/B-бенчмарков OpenAI-совместимых LLM-серверов) против одного общего сервера `qwen-start multi`, видя только замороженный контракт [CONTRACT.md](CONTRACT.md) и не читая код друг друга.

Артефакты: [CONTRACT.md](CONTRACT.md), промпты [backend](prompts/backend-PROMPT.md) / [frontend](prompts/frontend-PROMPT.md) / [qa](prompts/qa-PROMPT.md), исходники [app/backend/](app/backend/), [app/frontend/](app/frontend/), [app/qa/](app/qa/), фикстуры [sample_data/fixtures.json](sample_data/fixtures.json), сырые метрики [bench-test23-3-agent-benchdesk.json](../../data/bench-test23-3-agent-benchdesk.json) и скриншоты [shots/](shots/).

## 1. Конфигурация и разделение ролей

Стенд: RTX 5060 8 GB VRAM (`sm_120`), Ryzen 5 5600, 48 GB DDR4, NVMe SSD, Windows 11 + WSL2 Ubuntu 24.04. Сервер: нативный Windows-билд upstream Basalt `55b688b` с профилем [configs/daily/multi.json](../../configs/daily/multi.json) (`qwen4-local`, `256K`, `kv=nvfp4`, `ple-io=direct`, `MTP spec=4`, `max-running=4`, `prompt-cache=8`, `vision=dynamic`, `temperature=0.6`, `min-p=0.01`, `127.0.0.1:8091`).

Три открытых терминала `pi 1.9.0 --thinking medium` работали параллельно в изолированных каталогах:

| Агент | Каталог | Задача и ограничения | Итоговый объём кода |
|---|---|---|---|
| Агент 1 (Backend) | [app/backend/](app/backend/) | Go 1.24+ stdlib-only (`GOPROXY=off`), REST API, SSE-раннер с пулом `concurrency`, атомарное JSON-хранилище, раздача `--static` | 12 файлов, 2 672 LOC |
| Агент 2 (Frontend) | [app/frontend/](app/frontend/) | Vanilla HTML/CSS/JS SPA без сборщиков, SVG-графики, светлая/тёмная тема, самопроверка через headless Chromium и Vision против мок-сервера | 3 файла, 1 819 LOC (плюс 2 тестовых хелпера) |
| Агент 3 (QA) | [app/qa/](app/qa/) | Слепой black-box набор Go-тестов по `CONTRACT.md` плюс программируемый Mock OpenAI SSE-сервер (`mockllm`), запрет читать `backend/` и `frontend/` | 9 файлов, 2 501 LOC |

Суммарно агенты написали **24 рабочих файла (6 992 строки кода)** без ручных правок с нашей стороны.

## 2. Телеметрия одного сервера Basalt на 8 GB VRAM

Все цифры ниже сняты из `day.log` без пропусков (133 строки `done`, из них 118 пришлись на Раунд 1, 6 на наш живой E2E-прогон и 9 на Раунд 2 правок).

| Этап | Ходы | Сгенерировано токенов | Медиана decode на ход | Пик live (все слоты) | Пик контекста | Медиана VRAM hit | PCIe spill | Preemptions / ошибки |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Раунд 1: слепая сборка (3 агента) | 118 | 136 638 | 45.5 tok/s (макс. ход 138.5) | 156 tok/s (3 слота) | 97 179 (Vision) | 50.8% | 0.0% | 0 / 0 |
| Раунд 2: багфикс (2 агента, тёплый кэш) | 9 | 3 015 | 70.1 tok/s (макс. ход 109.3) | 114 tok/s (2 слота) | 70 914 | 53.7% | 0.0% | 0 / 0 |
| Итого работа агентов (Р1 + Р2) | 127 | 139 653 | 45.9 tok/s | 156 tok/s | 97 179 | 50.9% | 0.0% | 0 / 0 |

Распределение нагрузки в Раунде 1 (~22 минуты wall-clock):

- Из 563 live-замеров генерации 387 замеров (**68.7%**) шли одновременно в 3 слотах, 102 замера в 2 слотах и 74 замера в 1 слоте.
- По слотам нагрузка распределилась так: `s1` выполнил 43 хода (`54 248` ток, пик `67.5K`), `s2` 8 ходов (`2 199` ток, пик `59.5K`), `s3` 35 ходов (`35 609` ток, пик `97.2K`), `s4` 32 хода (`44 582` ток, пик `57.8K`). Компакций контекста не было (`0`).
- Агент фронтенда провёл **24 Vision-хода**, накопив до **12 PNG в контексте (`18 784` image-токенов)** одновременно с работой двух Go-агентов. На новых PNG кодировщик (`vision=dynamic`) занимал `281-1108 мс`, на повторных ходах из кэша `0.9-2.3 мс`.
- Физических `6.7-7.0 GiB` RAM оставалось свободно на всём протяжении прогона, но когда одновременно работали 3 слота, Chromium и компиляция `go test -race`, 7 раз сработало предупреждение `basalt: warning: commit charge low (2874-3069 MiB free)`. Сервер отказался от дополнительного паркинга неактивных диалогов в RAM, ни один активный слот не сбросился, `pcie` остался `0.0%`.
- В Раунде 2 контексты `61.5K` (`s4`) и `70.9K` (`s1`) переиспользовались с кэш-хитом **99.8%**, prefill занял `0.3-0.5 с`, оба агента внесли правки и прогнали тесты меньше чем за минуту.

## 3. Слепая интеграция: что поймал QA и как прошли правки

Собственные наборы проверок у всех трёх агентов прошли до стыковки:
- `backend/`: `go vet ./...` и `go test -race -count=1 ./...` (`api`, `runner`, `store`) 100% PASS.
- `frontend/`: `node --check app.js` PASS, рендер пользовательского и LLM-текста через `textContent`, 7 самопроверенных скриншотов в светлой/тёмной теме и на `390px`.
- `qa/`: `go vet ./...` и `go test -race -count=1 ./mockllm ./qautil` 100% PASS.

### Раунд 1 (первый слепой запуск `qa/` против `./benchdesk --static ../frontend`): 16 / 18 PASS

С первой попытки без единой правки прошли: `/health`, CRUD/дефолты/сортировка и 10/10 кейсов валидации сьютов, 9/9 кейсов валидации прогонов, передача `api_key` без утечки в JSON и на диск, точные формулы `p50/p95` и `decode_tps`, фильтры, fault-tolerance (SSE + reasoning + non-streaming fallback + битый SSE JSON + HTTP 500 + таймаут), отмена и удаление (`200/409/204/404`), изоляция снэпшота сьюта, A/B Compare, экспорт `markdown`/`json` и параллельные прогоны под `-race`.

Упали ровно 2 теста, и оба показали пользу независимой проверки по контракту:

1. `TestStaticRouting` поймал настоящий баг в `backend/`: в [api.go](app/backend/internal/api/api.go) пути `/api/*` передавались в `http.ServeMux` без catch-all обработчика. Запрос `GET /api/does-not-exist` падал в стандартный `http.NotFound` и возвращал `text/plain; charset=utf-8` (`404 page not found`) вместо JSON `{"error": "..."}` с `Content-Type: application/json`, как требует §1 [CONTRACT.md](CONTRACT.md). Причём в собственном `api_test.go` Агент 1 написал комментарий `// Unknown api route -> JSON 404`, но проверил только `StatusCode == 404`, не проверив тело и заголовок, поэтому пропустил свой же баг.
2. `TestConcurrencyLimit` вскрыл баг в коде самого `qa/`: в [concurrency_test.go](app/qa/concurrency_test.go) цикл `for i := 0; i < 6; i++` назначал всем 6 кейсам одинаковый `ID: "conc_case"` (забыв `fmt.Sprintf`). Строгий валидатор Агента 1 вернул `400 {"error":"duplicate case id: conc_case"}`, из-за чего проверка `peakInFlight` в Раунде 1 не дошла до запуска.

### Раунд 2 (короткие багфикс-промпты в те же вкладки `backend/` и `qa/`): 18 / 18 PASS

Фронтенд во втором раунде не трогали. Агент 1 добавил проверку `mux.Handler(r)` в `api.go` + тест `TestUnknownAPIRouteReturnsJSON404` и пересобрал бинарник; Агент 3 исправил генерацию `conc_case_%d` в `concurrency_test.go`. Повторный полный прогон `BENCHDESK_URL=http://127.0.0.1:18090 go test -race -v -count=1 .` прошёл полностью за **13.37 с**:

- `TestStaticRouting`: **PASS** (`0.01s`), прямой `curl -i /api/does-not-exist` вернул `404 Not Found`, `Content-Type: application/json`, `{"error":"not found"}`.
- `TestConcurrencyLimit`: **PASS** (`1.58s`), подтвердив реальную параллельную работу пула воркеров (`2 <= peakInFlight <= 3` при `concurrency=3`).
- Итог слепого black-box набора под `-race`: **18 / 18 PASS (100%)**.

## 4. Живой E2E через все 3 слоя и визуальный аудит

После стыковки проверили реальную цепочку `Headless Chromium (1440x960) -> backend/benchdesk --static ../frontend -> живой Basalt 127.0.0.1:8091 (qwen4-local)`:

- Через API создали сьют на 2 задачи (`math_exact`: `37 * 43` с проверкой подстроки `1591`; `go_atomic`: пакет `atomic.Int64` с проверкой `sync/atomic`) и запустили два живых прогона: `qwen4_t06_2slot` (`t=0.6`, `concurrency=2`) и `qwen4_t02_1slot` (`t=0.2`, `concurrency=1`).
- Оба прогона завершились `completed` с результатом `2/2` PASS (`TTFT p50` `895.3` против `625.4 мс`, `Decode p50` `29.8` против `65.1 tok/s`), `/api/compare` посчитал дельты (`TTFT -269.9 мс / -30.1%`, `Decode +35.4 tok/s / +118.7%`).
- В браузере на живом Go-бинарнике открыли дашборд, переключились в A/B Compare и вкладку сьютов: **0 ошибок консоли, 0 JS-исключений, 0 упавших API-запросов** (только стандартный браузерный `404 /favicon.ico`).

![Живой дашборд BenchDesk с реальными прогонами Basalt](shots/integrated_live_dashboard.png)

![Живое A/B-сравнение двух прогонов Qwen4 в BenchDesk](shots/integrated_live_compare.png)

Дополнительные скриншоты фронтенда в архиве: [desktop_dark.png](shots/desktop_dark.png), [inspector_light.png](shots/inspector_light.png), [suites_light.png](shots/suites_light.png), [mobile_light.png](shots/mobile_light.png).

Что осталось в UI без правок (два мелких визуальных штриха, намеренно не трогали во 2-м раунде):
1. На SVG-графике A/B Compare столбцы `TTFT (мс, 600-1100)` и `Decode (tok/s, 30-95)` используют одну общую шкалу Y, поэтому столбцы `tok/s` выглядят очень низкими рядом с миллисекундами. Их стоит разнести в два отдельных мини-графика со своими осями.
2. В инспекторе прогона ([inspector_light.png](shots/inspector_light.png)) крайняя правая повёрнутая подпись оси X (`sec_sqli_fix`) обрезается примерно на 2 символа у правого края SVG.

## 5. Как воспроизвести и запустить руками

В WSL2 (с поднятым на Windows `qwen-start multi` или `qwen-start daily` на порту `8091`):

```bash
cd tests/23-benchdesk-3-agent-team/app/backend
GOPROXY=off go build -o /tmp/benchdesk ./cmd/benchdesk
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  /tmp/benchdesk --addr 127.0.0.1:8095 --data-dir /tmp/benchdesk-data --static ../frontend
```

Откройте `http://127.0.0.1:8095` в браузере, создайте сьют во вкладке «Сьюты и запуск» и укажите `Base URL = http://127.0.0.1:8091`, `Model = qwen4-local`. Прогон слепого QA-набора против работающего сервера:

```bash
cd tests/23-benchdesk-3-agent-team/app/qa
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  BENCHDESK_URL=http://127.0.0.1:8095 go test -race -v -count=1 .
```

## 6. Вывод

Запуск 3 независимых агентных сессий (`backend`, `frontend` с Vision и слепой `qa`) на одной RTX 5060 8 GB с профилем `multi` оказался практически рабочим: 68.7% времени все три агента генерировали одновременно (пик `156 tok/s`, до `97.2K` контекста с 12 PNG, `0` preemptions и `0%` PCIe spill), выдали 6 992 строки кода за ~22 минуты и сошлись с первого слепого стыка на `16/18` (`18/18` после одного минутного раунда правок на тёплом KV-кэше). Главный ограничитель на 48 GB RAM под Windows проявился в `commit charge` при одновременной работе Basalt, Chromium и `go test -race` (достаточный файл подкачки Windows убирает эти предупреждения). Главная практическая находка по процессу: замороженный API-контракт плюс отдельный слепой QA-агент ловят реальные дефекты интеграции, которые авторский юнит-тест пропускает.
