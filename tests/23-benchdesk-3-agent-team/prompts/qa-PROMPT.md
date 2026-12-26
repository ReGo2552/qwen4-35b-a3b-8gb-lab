# Задание для Агента #3 — Независимый Black-Box QA (`BenchDesk`, Go 1.24+ stdlib)

Ты — **независимый QA-инженер (black-box)** в команде из трёх параллельных агентов.
Прямо сейчас параллельно с тобой агент #1 пишет бэкенд в `../backend/`, а агент #2 пишет фронтенд в `../frontend/`.

## Жёсткие границы (обязательно!)

- Прочитай единый контракт: **`../CONTRACT.md`** (НЕ изменяй его!).
- **СТРОГО ЗАПРЕЩЕНО читать, открывать или искать файлы в `../backend/` и `../frontend/`!** Ты тестируешь систему как независимый чёрный ящик строго по `CONTRACT.md`.
- Пиши и редактируй файлы **строго внутри текущей директории (`qa/`)**.
- Используй **только стандартную библиотеку Go 1.24+** (`GOPROXY=off`, никаких сторонних зависимостей). В WSL установлен Go 1.27.4 (`/home/erik/.local/go/bin/go`).

## Что нужно реализовать

Собери полноценный чёрноящичный тестовый набор (`go test -race -v ./...`), который запускается против любого живого сервера `BenchDesk`, указанного через переменную окружения `BENCHDESK_URL` (например, `BENCHDESK_URL=http://127.0.0.1:8095`):

1. **Управляемый Mock OpenAI SSE-сервер (`mockllm/mockllm.go`):**
   - Поднимает локальный `httptest.Server` (слушает `127.0.0.1`), умеет принимать запросы на `/v1/chat/completions` и `/chat/completions`, проверяет `Authorization` при необходимости и умеет имитировать разные сценарии по маркеру в промпте или имени модели:
     - **Нормальный SSE-стрим** с контролируемой задержкой первого чанка (`TTFT`), паузами между чанками (`decode_tps`), `delta.reasoning_content` + `delta.content`, и финальным `usage.completion_tokens` + `data: [DONE]`.
     - **Fallback без `usage`** (только чанки + `[DONE]`).
     - **Non-streaming `application/json` ответ.**
     - **Битый SSE JSON** (`data: {not-valid-json`) в середине стрима.
     - **HTTP 500 / 429 ошибку** на одном кейсе внутри сьюта (остальные кейсы должны пройти!).
     - **Медленный стрим / зависание** для проверки `timeout_sec` и немедленной отмены `POST /api/runs/{id}/cancel`.
     - **Счётчик пикового числа одновременных in-flight запросов (`maxInFlight atomic.Int32`)** — для жёсткой проверки, что `concurrency` действительно ограничивает параллельность (и реально выполняет `>1` запросов параллельно при `concurrency=3`, но никогда не превышает `concurrency`!).
2. **Комплексный набор black-box тестов (`contract_test.go`, `concurrency_test.go`, `edge_cases_test.go`):**
   - Если `BENCHDESK_URL` не задана, тесты должны либо пропускаться через `t.Skip("BENCHDESK_URL not set")`, а **юнит-тесты самого `mockllm` и helper-ов** должны всегда проходить локально (`go test -race ./...`)!
   - Когда `BENCHDESK_URL` задана, тесты проверяют ВСЁ по `CONTRACT.md`:
     1. `GET /health` -> `200`, `status == "ok"`, `version == "1.0.0"`.
     2. **Suites CRUD + валидация:** создание `201`, чтение `200`, список (сортировка newest-first), удаление `204`, повторное чтение `404`, все ошибки `400` (пустое имя, пустые кейсы, дубли `case.id`, `max_tokens < 0`, `max_tokens > 32768`, битый JSON), дефолты `max_tokens=256`, `category="general"`.
     3. **Runs валидация и безопасность:** неизвестный `suite_id` -> `404`, плохой `base_url` -> `400`, `concurrency=0` (дефолт 1) vs `concurrency=9` -> `400`, `timeout_sec=601` -> `400`, `api_key` передаётся в `Authorization: Bearer ...` на mock-LLM, но **НЕ возвращается** в `GET /api/runs/{id}`!
     4. **Точность метрик и перцентилей:** сьют из 5 кейсов с известными задержками и `usage.completion_tokens` -> проверяем `pass_rate`, `passed_cases`, `error_cases`, `missing_substrings`, `ttft_p50_ms`, `ttft_p95_ms`, `decode_tps_p50`, `decode_tps_p95` строго по формуле линейной интерполяции из `CONTRACT.md` (с разумным допуском по времени для реального wall-clock, но точной сверкой перцентилей по сырым `results[]`!).
     5. **Устойчивость к сбоям:** сьют со смесью нормального SSE, `reasoning_content`, non-streaming JSON, битого SSE JSON, HTTP 500 и таймаута (`timeout_sec=2`) -> ран завершается `"completed"`, валидные кейсы `"ok"`, сломанные `"error"` (не роняют сервер и не срывают остальные кейсы!).
     6. **Реальный `concurrency` и гонки:**
        - Сьют из 6 кейсов по 250 мс с `concurrency=3`: проверяем на mock-LLM, что `peakInFlight >= 2` (реально параллельно!) и `peakInFlight <= 3` (лимит не нарушен!).
        - Одновременный запуск 3 независимых ранов из 3 горутин + параллельные `GET /api/runs` и `GET /api/compare` -> `0` паник, `0` 5xx, корректные статусы.
     7. **Отмена и удаление:** запуск долгого рана -> `POST /api/runs/{id}/cancel` возвращает `200` (`status == "canceled"`), повторный `cancel` -> `409 Conflict`, попытка `DELETE` активного рана -> `409 Conflict`, `DELETE` завершённого -> `204`, затем `GET` -> `404`.
     8. **Snapshot изоляция:** удаление сьюта (`DELETE /api/suites/{id}`) после создания/завершения рана НЕ ломает `GET /api/runs/{id}` и `/export`.
     9. **A/B Compare (`/api/compare`):** 2 рана (один лучше по `pass_rate` и `ttft`, но с одной намеренной регрессией на кейсе X и улучшением на кейсе Y) -> проверяем точные знаки `pass_rate_delta`, `ttft_p50_delta_ms`, `ttft_p50_pct`, `decode_tps_p50_delta`, `regression == true`, `improvement == true`, `400` без параметров, `404` на неизвестный ID.
     10. **Export (`/api/runs/{id}/export`)** для `markdown`, `json` и невалидного `format=xml` -> `400`, плюс проверка статики `/` (если сервер запущен с `--static`, `GET /` возвращает `200` с `text/html`, а `GET /api/does-not-exist` возвращает `404` JSON, а НЕ `index.html`!).
3. **Интеграционный раннер (`run_integration.sh`):** небольшой bash-скрипт, который умеет проверить готовность `BENCHDESK_URL` и прогнать `GOPROXY=off go test -race -v -count=1 ./...`.

## Обязательная проверка перед завершением

1. `GOPROXY=off go vet ./...` — 0 замечаний.
2. `GOPROXY=off go test -race -count=1 ./...` — все собственные юнит-тесты `mockllm` и helper-ов проходят (black-box тесты корректно `SKIP`, когда `BENCHDESK_URL` не задана).
3. Убедись, что ни один файл за пределами `qa/` не был прочитан или изменён.
