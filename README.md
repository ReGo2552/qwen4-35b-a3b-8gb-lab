# Qwen4-35B-A3B на 8 GB VRAM (RTX 5060 + 48 GB RAM)

> [English: README_EN.md](README_EN.md) | [Выводы и чек-лист (23 теста): docs/conclusions.md](docs/conclusions.md) | [Быстрый старт LoRA + Vision: docs/uncensored-quickstart.md](docs/uncensored-quickstart.md) | [Форк с runtime LoRA: basalt-qwen4-lora](https://github.com/ReGo2552/basalt-qwen4-lora) | [Веб-презентация Qwen4](https://rego2552.github.io/qwen4-showcase/)

Лабораторный журнал с замерами, конфигами и реальными агентными тестами `Qwen4-35B-A3B` (`NVFP4` и `UD-IQ4_XS`) на домашнем ПК с видеокартой 8 ГБ. Все цифры получены на одном стенде.

## Итоги 23 тестов

Подробный разбор паттернов, граблей и практический чек-лист вынесены в [docs/conclusions.md](docs/conclusions.md).

- Актуальная повседневная связка: нативный Windows-билд upstream [Basalt `55b688b`](https://github.com/jesdga95/basalt/commit/55b688be42847ea093d9b9391d045b1561162508) (профиль [daily](configs/daily/daily.json): чистая база `qwen4-local`, `256K`, `MTP spec=4`, `kv=nvfp4`, `ple-io=direct`, `vision=dynamic`, `temperature=0.6`, `min-p=0.01` на `127.0.0.1:8091`) + `pi 1.9.0` (`--thinking medium`). Старт ~21 с, ~16,3 ГиБ свободной RAM, 100% точность на метках + PNG вплоть до `227,8K` ([Тест 19](tests/19-windows-daily-profiles/REPORT.md)). Адаптер `OpenUncensored` вынесен в профиль [lora](configs/daily/lora.json) и включается по требованию.
- Выбор модели и сэмплинга ([Тест 17](tests/17-lora-sampling-ab/REPORT.md), 70 прогонов; [Тест 21](tests/21-f1-vision-rematch/REPORT.md), реванш F1): чистая база с `temp=0.6, min_p=0.01` заметно точнее `OpenUncensored` в аналитике и коде без автотестов (`14/14` против `10/14`, 0 критичных ошибок и `10-11/12` чистых PNG на 245K-контексте против 4 багов и `6/12` PNG у `OpenUncensored` на `temp=1.0`), быстрее на 20% и не даёт ложных отказов на defensive-security (`4/4`). `OpenUncensored` держит паритет в многошаговых задачах с автотестами (`2/6` на `eval_hard`).
- Несколько агентов на одной 8 ГБ карте ([Тест 22](tests/22-multi-agent-8gb/REPORT.md), [Тест 23](tests/23-benchdesk-3-agent-team/REPORT.md), профиль [multi](configs/daily/multi.json)): оптимум на RTX 5060 8 ГБ + 48 ГБ RAM это `3-4` параллельных слота (`max-running=3..4`, `prompt-cache=8`). Простой слот не тормозит соло-работу (`95-98.5 tok/s`), суммарный throughput растёт до `134-136 tok/s` на синтетике и до `156 tok/s` на живой команде из 3 параллельных `pi`-агентов (Go backend + SPA frontend с 24 Vision-ходами + слепой Go QA): 6 992 LOC за ~22 мин, 68.7% времени в 3 активных слотах одновременно, `0` preemption и `18/18` PASS под `-race` после одного минутного раунда правок. Выше 4 слотов идти смысла нет (на 8 слотах начинается вытеснение на SSD `7.3%`).
- В живом агентном прогоне с Vision ([Тест 20](tests/20-basalt-vision-dashboard/REPORT.md), 122 хода, 38 PNG в контексте, пик `136,9K`, `OpenUncensored`) модель держала медиану `110,2 tok/s` (пик `155,6 tok/s`, `0%` PCIe) и глазами по чек-листу нашла и починила 4 визуальных бага.
- Локальная модель надёжно закрывает greenfield и brownfield до ~20K LOC на Go, Rust, TypeScript, C, Python и Docker, когда у агента есть компилятор, линтер, автотесты и LSP (`gopls` / `rust-analyzer`).
- Без машинной проверки (статистика, графики без Vision, ядерный код без QEMU) она пропускает тихие логические ошибки при формальном `exit 0`. В аналитике помогает программная сборка `REPORT.md` из `output/metrics/` с `assert` ([Тест 14](tests/14-lab-logs-analytics-basalt/REPORT.md)), а в графиках и UI: проверка PNG через Vision по конкретному чек-листу ([Тест 18](tests/18-basalt-vision-multimodal/REPORT.md), [Тест 20](tests/20-basalt-vision-dashboard/REPORT.md)).

## Стенд и эволюция скорости

Железо: RTX 5060 (8151 MiB VRAM, Blackwell `sm_120`, драйвер `621.24`), Ryzen 5 5600, 48 GB DDR4, NVMe 1 TB, Windows 11 + WSL2 Ubuntu 24.04.

| Этап / движок | Контекст и KV | Холодный старт | Скорость в задачах | Особенности |
|---|---|---:|---|---|
| `llama.cpp b12995` (HDD, `UD-IQ4_XS`) | `32K` `q8_0` | ~3.5 мин | 38-42 tok/s | Длинные агентные сессии не влезали |
| [Strata `0.2.29`](https://github.com/Niko1221/Strata) (NVMe, `UD-IQ4_XS`, `A3/A5`) | `128K` `int8` / `256K` `q4_0` | ~46 с | 80-106 tok/s (`86.5` на 244K) | Детали тюнинга `STRATA_RAM_KEEP_GIB=4` в [docs/llama-vs-strata-benchmarks.md](docs/llama-vs-strata-benchmarks.md) |
| Basalt `v0.7.3` (`NVFP4`, `B5`, `DFlash 2`) | `256K` `nvfp4` | 26 с | 78-97 tok/s, prefill 4.3-5.8K tok/s | 1 292 слота VRAM, без runtime LoRA ([Тест 08](tests/08-basalt-vs-strata-8gb/REPORT.md)) |
| Форк [`basalt-qwen4-lora`](https://github.com/ReGo2552/basalt-qwen4-lora) (`91473ce`) | `256K` `nvfp4` | ~22 с | 92-113 tok/s (32K, LoRA) | Горячая загрузка LoRA по HTTP, но PNG с LoRA заблокированы ([Тест 16](tests/16-basalt-lora-prefix-cache-8gb/REPORT.md)) |
| Upstream Basalt `55b688b` (`daily`, текущий) | `256K` `nvfp4`, `ple-io=direct` | ~22 с | 110.2 tok/s медиана (пик `155.6`), `16.2 ГиБ` RAM | Vision + LoRA одновременно, elastic KV, 0% PCIe ([Тесты 19-20](tests/19-windows-daily-profiles/REPORT.md)) |

## Быстрый запуск (актуальный профиль `daily`)

Нативный Windows upstream Basalt `55b688b` (`http://127.0.0.1:8091/v1`, по умолчанию чистая база `qwen4-local` с Vision и `temp=0.6, min_p=0.01`; адаптер `OpenUncensored` включается профилем `lora`):

```powershell
. .\configs\launchers\qwen-day.ps1
qwen-day-start       # запуск сервера (профиль daily: чистая база, 256K, Vision)
qwen-day-start multi # запуск сервера под 3-4 параллельных агента (max-running=4)
qwen-day             # pi на чистой базе (автостарт daily)
qwen-day-start lora  # запуск сервера с OpenUncensored (база + qwen4-open, Vision)
qwen-day-lora        # pi на OpenUncensored (автостарт lora; внутри /day base -> база)
qwen-day-stop        # остановка сервера и освобождение VRAM
```

Подробности по API, запасным профилям (`light`, `text`) и форку см. в [docs/uncensored-quickstart.md](docs/uncensored-quickstart.md). Архивные лаунчеры прошлых тестов (`qwen4-basalt.ps1`, `qwen4-basalt-lora.*`, `qwen4-strata-*`, `qwen4-llamacpp-go.ps1`) лежат в [configs/launchers/](configs/launchers/).

## Документация и конфиги

- [docs/conclusions.md](docs/conclusions.md): сводные выводы, повторяющиеся сбои и практический чек-лист.
- [docs/uncensored-quickstart.md](docs/uncensored-quickstart.md): запуск `daily` (`55b688b`, Vision + LoRA) и запасного форка `basalt-qwen4-lora`.
- [docs/troubleshooting.md](docs/troubleshooting.md): ошибки настройки Strata, `pi`, PowerShell 5.1 и их обходы.
- [docs/hardware-and-setup.md](docs/hardware-and-setup.md) и [docs/llama-vs-strata-benchmarks.md](docs/llama-vs-strata-benchmarks.md): архив выбора `UD-IQ4_XS`, настройки NVMe и серий замеров `F1-F5` / `A1-A5`.
- [configs/daily/](configs/daily/), [configs/launchers/qwen-day.ps1](configs/launchers/qwen-day.ps1), [configs/pi/qwen-day.ts](configs/pi/qwen-day.ts): актуальный конфиг сервера и расширение `pi`.
- [configs/prompts/go-system-prompt.md](configs/prompts/go-system-prompt.md): системный промпт под Go 1.22+.

## Сводка всех 23 тестов

Сырые JSON-замеры лежат в [data/](data/).

| № | Отчет и артефакты | Движок / агент | GPU время | Пик контекста | Медиана decode | Короткий вердикт |
|---|---|---|---:|---:|---:|---|
| 01 | [Go single-turn](tests/01-go-single-turn/REPORT.md) | `llama.cpp` / Strata `A3` | ~1-2 мин | 32K / 128K | 41 / 92 tok/s | `temp=0.6`, `min_p=0.01`, `high` убрали CJK и подняли `go build` с 0/3 до 2-3/3 |
| 02 | [WaveLab 128K](tests/02-agent-wavelab-128k/REPORT.md) ([app](tests/02-agent-wavelab-128k/app/)) | Strata `A3` / `pi` | ~27 мин | 124.3K | 85.5 tok/s | 42 файла React/TS/Canvas/Audio, 82/82 тестов, слепая правка 4.5/5 багов |
| 03 | [DevOps private repo](tests/03-devops-private-repo/REPORT.md) | Strata `A3` / `pi` | 1.4 мин | ~22K | 82.0 tok/s | Упаковка скрипта в GitHub-репо за 82 с; зафиксирована утечка CJK без `min_p` |
| 04 | [Kuzbass Smog ML+Go](tests/04-kuzbass-smog-ml-go/REPORT.md) ([app](tests/04-kuzbass-smog-ml-go/app/)) | Strata `A3` / `pi` | 19.1 мин | 117.4K | 92.5 tok/s | LightGBM -> stdlib Go (418 деревьев), паритет `< 1e-4`, 5/5 слепой багфикс |
| 05 | [Antislop showcase](tests/05-frontend-antislop-showcase/REPORT.md) ([live](https://rego2552.github.io/qwen4-showcase/)) | Strata `A3` / `pi` | 18.7 мин | 122.9K | 89.5 tok/s | Веб-презентация под `antislop`, 100% PASS на 1440/820/390px, деплой на GH Pages |
| 06 | [P2P E2EE Go messenger](tests/06-p2p-e2ee-messenger-go/REPORT.md) ([repo](https://github.com/ReGo2552/messenger_qwen4_35b_a3b)) | Strata `A3` / OpenCode 128K | 7.38 ч | 128K (38 комп.) | 83.4 tok/s | 14.2K LOC, 108 тестов, 6/6 криптофиксов; вскрыт потолок 128K на brownfield |
| 07 | [P2P E2EE groups 256K](tests/07-p2p-groups-256k-pi-lsp/REPORT.md) ([repo](https://github.com/ReGo2552/messenger_qwen4_35b_a3b)) | Strata `A5` / `pi` 256K + `gopls` | 55.1 мин | 243.9K (1 комп.) | 86.5 tok/s | +5.8K LOC (20.2K всего, 129 `-race` тестов); 4x быстрее Теста 06 при 4.5x коде |
| 08 | [Basalt vs Strata 8 GB](tests/08-basalt-vs-strata-8gb/REPORT.md) | Basalt `B1-B5` vs Strata `A3/A5` | bench | 128K / 256K | 97 Go / 74 RU | Basalt: 2.9-3.7x быстрее prefill, старт 26 с, 1 292 слота на 256K |
| 09 | [Rust TUI «Танчики»](tests/09-basalt-rust-tanks-256k/REPORT.md) ([app](tests/09-basalt-rust-tanks-256k/app/)) | Basalt `B5` / `pi` + `rust-analyzer` | 28.99 мин | 177.1K (0 комп.) | 78.3 tok/s | 4.5K LOC, 42/42 тестов, `clippy -D warnings`, 0 `unsafe`, 4 мелких UX-бага |
| 10 | [5 лаб ОС/UNIX](tests/10-everyday-university-labs-basalt/REPORT.md) | Basalt `B5` / `pi` (5 сессий) | 23.53 мин | ~89K (0 комп.) | 81.3 tok/s | 4/5 готовы; пропускала PDF и ушла в `objdump libc` на баге `pselect` |
| 11 | [Анализ F1 1950-2026](tests/11-f1-data-analysis-basalt/REPORT.md) ([app](tests/11-f1-data-analysis-basalt/app/)) | Basalt `B5` / `pi` (без vision) | 18.81 мин | 144.3K (0 комп.) | 80.7 tok/s | Чистый пайплайн (20.9 с), но 7 стат-ошибок и 2/11 чистых PNG |
| 12 | [4 ML-ноутбука ИАД](tests/12-iad-ml-labs-basalt/REPORT.md) ([notebooks](tests/12-iad-ml-labs-basalt/notebooks/)) | Basalt `B5` / `pi -p` (4 сессии) | 20.61 мин | 62.2K (0 комп.) | 86.5 tok/s | 4/4 `nbconvert` OK, но слепой markdown, `fillna(-1) <= 3` и пустые силуэты |
| 13 | [3 модуля ядра + Docker](tests/13-os-unix-kernel-labs-basalt/REPORT.md) ([app](tests/13-os-unix-kernel-labs-basalt/app/)) | Basalt `B5` / `pi -p` (4 сессии) | 11.66 мин | 40.9K (0 комп.) | 85.4 tok/s | 3/4 готовы, rootless `.ko` build, но 0/3 QEMU -> panic в `lab5` + `md5sum /dev/zero` |
| 14 | [Анализ своих логов](tests/14-lab-logs-analytics-basalt/REPORT.md) ([app](tests/14-lab-logs-analytics-basalt/app/)) | Basalt `B5` / `pi -p` (без vision) | 12.36 мин | 103.8K (0 комп.) | 78.5 tok/s | Лучший DS-прогон: 748/748 запросов, авто-отчет за 4.6 с, 9-10/12 чистых PNG |
| 15 | [Basalt routed LoRA (`aa33b0f`)](tests/15-basalt-routed-lora-8gb/REPORT.md) | `basalt-qwen4-lora` (WSL2, без кэша) | bench | 8K / 45K / 81K | 76-90 tok/s (8K) | Первые замеры routed LoRA на 8 ГБ; зафиксирован штраф без prefix cache (`7.28 с` TTFT) |
| 16 | [LoRA + prefix cache (Windows vs WSL2)](tests/16-basalt-lora-prefix-cache-8gb/REPORT.md) | `basalt-qwen4-lora` `main` (`91473ce`) | bench | 128K / 256K (33K warm) | 92-113 tok/s (Win 256K) | Нативный Windows 256K + `--ple-io ram` + `--lora-vram-mib 4`: 0 на SSD, 1 338 слотов, TTFT `0.35 с` |
| 17 | [Base vs OpenUncensored и сэмплинг (2x2 A/B)](tests/17-lora-sampling-ab/REPORT.md) | Upstream `daily` / Python + `pi-eval` | 70 прогонов | 256K (`medium`) | 114-119 tok/s | `base_t06`: `13/13`, -20% к времени vs `t=1.0`, `14/14` код vs `10/14` у LoRA; на `eval_hard` паритет `2/6` |
| 18 | [Vision + LoRA](tests/18-basalt-vision-multimodal/REPORT.md) | Форк Win + upstream WSL2 / `pi` | bench | 33.1K | см. отчёт | База 9/9. Форк отклоняет PNG с LoRA, upstream с адаптером 8/9 после рестарта |
| 19 | [Повседневные профили Windows](tests/19-windows-daily-profiles/REPORT.md) | Upstream Basalt `55b688b` / `pi` | bench | 227.8K (PNG+LoRA) | 107-168 tok/s (32K) | Профиль `daily`: `MTP spec=4`, `kv=nvfp4`, `ple-io=direct`, `vision=dynamic` (`16.2 ГиБ` RAM, 100% точность на `227K`) |
| 20 | [Vision + LoRA дашборд](tests/20-basalt-vision-dashboard/REPORT.md) ([app](tests/20-basalt-vision-dashboard/app/)) | Upstream `daily` (`OpenUncensored`) / `pi` | 13.71 мин | 136.9K (38 PNG, 0 комп.) | 110.2 tok/s (пик 155.6) | Замкнутый Vision-QA в headless Chromium: нашла и починила 4 визуальных бага на `v1->v2`; остался скролл таблицы на `1440px` |
| 21 | [Реванш F1 с Vision (`v1` vs `v2`)](tests/21-f1-vision-rematch/REPORT.md) ([app](tests/21-f1-vision-rematch/app/)) | Upstream `daily` (`open_t10` vs `base_t06`) / `pi` | 16.1 / 37.1 мин | 174.4K / 245.3K (0 комп.) | 109.7 / 94.8 tok/s (пик 160.8) | На `base_t06`: 0 критичных стат-багов, 0 CJK, 10-11/12 чистых PNG (починила 8 графиков глазами) против 4 багов и 6/12 у `open_t10` |
| 22 | [Максимум одновременных агентов (1-8 слотов)](tests/22-multi-agent-8gb/REPORT.md) | Upstream `55b688b` (`slots=1..8`) / `pi-eval` | bench | 209.1K (`4x52K` KV) | 134-136 tok/s суммарно (`3-4` слота) | Оптимум `3-4` агента (`44-47` / `32-35 t/s` на слот, соло `95-98.5 t/s`, 4 PNG разом, `workers=3` `6/6` быстрее `w=1`); на `8` SSD `7.3%` |
| 23 | [Команда из 3 агентов: BenchDesk](tests/23-benchdesk-3-agent-team/REPORT.md) ([app](tests/23-benchdesk-3-agent-team/app/)) | Upstream `multi` / 3x `pi` (Go + SPA Vision + QA) | ~22 мин (+1 мин фикс) | 97.2K (12 PNG, 0 комп.) | 45.9 tok/s на ход (пик 156 суммарно) | 6 992 LOC, 68.7% времени в 3 слотах, `0` preemption, слепой стык `16/18` -> `18/18` `-race` PASS, живой E2E на Basalt `0` JS-ошибок |
