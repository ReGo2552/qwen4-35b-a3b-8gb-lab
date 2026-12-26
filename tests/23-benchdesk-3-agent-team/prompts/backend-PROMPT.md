# Задание для Агента #1 — Backend (`BenchDesk`, Go 1.24+ stdlib)

Ты — **Backend-инженер** в команде из трёх параллельных агентов.
Другие два агента прямо сейчас параллельно разрабатывают `../frontend/` (Web UI) и `../qa/` (чёрноящичные интеграционные тесты).

## Границы и контракт

- Прочитай единый контракт: **`../CONTRACT.md`** (НЕ изменяй его!).
- Пиши и редактируй файлы **строго внутри текущей директории (`backend/`)**. Не заглядывай в `../frontend/` и `../qa/` и не трогай их.
- Используй **только стандартную библиотеку Go 1.24+** (`GOPROXY=off`, никаких сторонних модулей). В WSL установлен Go 1.27.4 (`/home/erik/.local/go/bin/go`).

## Что нужно реализовать

Собери чистый, потокобезопасный, хорошо структурированный Go-сервер `BenchDesk`:
1. Точка входа `cmd/benchdesk/main.go` (сборка `go build -o benchdesk ./cmd/benchdesk`) с флагами `--addr`, `--data-dir`, `--static`, а также корректным graceful shutdown по `SIGINT`/`SIGTERM`.
2. Хранилище (`internal/store/`): персистентность suites и runs на диске (`--data-dir/suites/*.json`, `--data-dir/runs/*.json`) с атомарной записью (temp-файл в той же директории + `os.Rename`), загрузкой существующих данных при старте, полной потокобезопасностью (`sync.RWMutex`) и защитой от утечки `api_key` (ключ никогда не пишется на диск и не возвращается в GET).
3. Движок прогонов (`internal/runner/`):
   - Асинхронный запуск `POST /api/runs` (`202 Accepted`), снимок кейсов сьюта на момент создания.
   - Строгий семафор на `concurrency` (`1..8` одновременных HTTP-запросов к LLM).
   - Нормализация `base_url` (`/v1/chat/completions` vs `/chat/completions`).
   - Аккуратный парсер OpenAI SSE (`text/event-stream`, игнор пустых строк/комментариев, `data: [DONE]`, устойчивость к битому JSON и сетевым обрывам, fallback для `application/json`, замер `ttft_ms` по первому непустому `delta.content` или `delta.reasoning_content`, корректный `decode_tps`, учёт `usage.completion_tokens` с fallback по числу чанков).
   - Реальная отмена `POST /api/runs/{id}/cancel` через `context.Context` (немедленно обрывает активные HTTP-запросы, помечает незавершённые кейсы `"canceled"`).
   - Точный расчёт перцентилей `p50`/`p95` строго по формуле линейной интерполяции из `CONTRACT.md` (только по кейсам со `status == "ok"`).
4. HTTP API (`internal/api/`):
   - Все эндпоинты из `CONTRACT.md`: `/health`, `/api/suites` (GET/POST/GET-by-id/DELETE), `/api/runs` (GET с фильтрами `?suite_id` и `?status`, POST, GET-by-id, POST `/cancel`, DELETE), `/api/compare?base=...&cand=...`, `/api/runs/{id}/export?format=markdown|json`.
   - Раздача статики из `--static` без перехвата `/api/*` и `/health`.
   - Все коды ошибок (`400`, `404`, `409`) в формате `{"error": "..."}`.
5. Подробные юнит- и интеграционные тесты (`go test -race -count=1 ./...`) с собственным `httptest.Server` (мок SSE, битый SSE, таймауты, отмена на лету, проверка `max_concurrency`, персистентность после рестарта стора, точная проверка формул `p50/p95` и `/api/compare`).

## Обязательная проверка перед завершением

1. `GOPROXY=off go vet ./...` — 0 замечаний.
2. `GOPROXY=off go test -race -count=1 ./...` — 100% PASS.
3. `GOPROXY=off go build -o benchdesk ./cmd/benchdesk` — бинарник собран и проходит живой smoke-тест (`./benchdesk --addr 127.0.0.1:18095 --data-dir /tmp/bd-smoke` + `curl /health`).
4. Оставь бинарник `backend/benchdesk` собранным и останови свой тестовый процесс.
