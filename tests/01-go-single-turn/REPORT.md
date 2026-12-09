# Тест 01: одиночные вопросы по Go (`llama.cpp` и Strata, глубина рассуждений)

Набор из шести разговорных вопросов по Go 1.22+ (`cases_realistic/`), проверяемых автоматическим раннером (`runner/main.go`): `go build ./...`, `go vet ./...`, подсчёт китайских символов (CJK) в ответе и проверка обрыва рассуждений.

## 1. Влияние системного промпта и сэмплинга (прогон на `llama.cpp`, 32K, ~40-42.5 tok/s)

| Кейс | Базовый (`temp=1.0`, без системного промпта) | Настроенный (`temp=0.6`, `min_p=0.01`, `go-system-prompt.md`, бюджет `4096`) |
|---|---|---|
| `r01_json_logging` (JSON-логирование HTTP) | FAIL (`undefined: toStr`, выдуман `rec.AddString`, 2m03s) | PASS (`go build` + `go vet`, `log/slog` + `Unwrap()`, 1m37s, 0 CJK) |
| `r02_explain_and_check_code` (ревью 6 багов) | проскок иероглифов и баг в фиксе `WithoutCancel(s.baseCtx)` | 6/6 критичных и 10 мелких проблем, чистый фикс, 0 CJK |
| `r03_parallel_urls` (500 URL, лимит 10, таймаут) | выдумала `sync/errgroup` в stdlib (FAIL) | PASS (`go build` + `go vet`, канальный семафор с меткой `loop:` и оговорка про `golang.org/x/sync/errgroup`) |
| `r04_project_structure_arch` (структура + Postgres + вебхуки) | не прогонялся на старом профиле | `cmd/` + `internal/`, `pgxpool`, Transactional Outbox с миграцией и воркером, 0 CJK |
| `r05_http_json_errors` (роутинг `/users/{id}` + JSON-ошибки) | опечатка в анонимной struct и выдуманный `http.RequestPattern(r)` | PASS (`go build` + `go vet`, `APIError` + `errors.As` + `r.PathValue` + `MaxBytesReader`, 0 CJK) |
| `r06_sync_map_trap` (подвох `sync.AtomicMap`) | ловушку заметила, но 3 CJK и баг с `unsafe.Pointer(&key)` | сразу указала, что `sync.AtomicMap` нет, сравнила варианты, написала `TTLCache[V any]`, 0 CJK |

Главные причины роста качества:
1. Системный промпт [configs/prompts/go-system-prompt.md](../../configs/prompts/go-system-prompt.md) фиксирует опору на стабильный Go 1.22+ stdlib и просит компактные примеры на 40-100 строк вместо длинных листингов на 250+ строк, где 35B-модель чаще путает типы.
2. Сэмплинг `temperature=0.6`, `min_p=0.01` убрал китайские иероглифы в русском тексте и снизил число выдуманных сигнатур.
3. Увеличение бюджета рассуждений с `2048` до `4096` убрало обрывы рассуждений на полуслове (на `2048` модель упиралась в потолок на 5 из 6 задач).

## 2. Сравнение `effort=low (2048)` и `effort=high (4096)` на Strata (`A3`, 128K `int8`)

Три компилируемых Go-кейса (`r01`, `r03`, `r05`) прогнали на лучшем агентном профиле Strata (`128K`, `kv=int8`, `kv-resident=32768`, `MTP on`, `STRATA_RAM_KEEP_GIB=4`) с одинаковым сэмплингом (`temp=0.6`, `min_p=0.01`) и системным промптом. Сырые данные: [data/bench-go-effort.json](../../data/bench-go-effort.json).

| Режим | Кейс | Время | Скорость | Токены ответа | Символов рассуждений | CJK | `go build` / `go vet` | Причина ошибки |
|---|---|---:|---:|---:|---:|---:|---|---|
| `low` (бюджет 2048) | `r01_json_logging` | 27.3 с | 92.1 tok/s | 2423 | 3890 | 0 | FAIL / FAIL | `slog.NewLogLogger(logger, ...)` вместо `logger.Handler()` |
| `low` (бюджет 2048) | `r03_parallel_urls` | 27.4 с | 90.8 tok/s | 2399 | 3610 | 0 | FAIL / FAIL | неиспользуемый `import "errors"` |
| `low` (бюджет 2048) | `r05_http_json_errors` | 37.2 с | 99.8 tok/s | 3389 | 7863 | 0 | FAIL / FAIL | забытый `import "context"` (`undefined: context`) |
| `high` (бюджет 4096) | `r01_json_logging` | 61.9 с | 89.6 tok/s | 5457 | 13738 | 0 | PASS / PASS | |
| `high` (бюджет 4096) | `r03_parallel_urls` | 33.0 с | 94.5 tok/s | 3026 | 6596 | 0 | PASS / PASS | |
| `high` (бюджет 4096) | `r05_http_json_errors` | 72.9 с | 86.8 tok/s | 5716 | 15459 | 0 | FAIL / FAIL | лишний неиспользуемый `import "context"` |

На `low (2048)` все три ответа пришли за 27-37 секунд, но ни один не собрался с первого раза из-за мелких ошибок в импортах и сигнатурах. На `high (4096)` два из трёх кейсов собрались чисто, а в третьем остался один неиспользуемый импорт; при скорости 87-95 tok/s время ожидания составило 33-73 секунды против 97-123 секунд в `llama.cpp`.

## Как повторить тест

```powershell
cd tests\01-go-single-turn
.\run-eval.ps1 -Profile tuned_t06 -Model qwen4-35b-a3b-ud-iq4_xs
```
