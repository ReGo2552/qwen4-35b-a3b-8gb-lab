# Qwen4-35B-A3B на 8 GB VRAM (RTX 5060 + 48 GB RAM)

> [English version: README_EN.md](README_EN.md) | [Глобальные выводы по всем 19 тестам: docs/conclusions.md](docs/conclusions.md) | [Форк Basalt с runtime LoRA: basalt-qwen4-lora](https://github.com/ReGo2552/basalt-qwen4-lora) | [Живая веб-презентация модели (создана самой Qwen4 по правилам antislop): rego2552.github.io/qwen4-showcase](https://rego2552.github.io/qwen4-showcase/)

Лабораторный журнал с замерами, скриптами запуска, разбором ошибок и агентными тестами модели Qwen4-35B-A3B (`Unsloth UD-IQ4_XS` и `NVFP4`) на домашнем ПК с видеокартой на 8 ГБ.

Здесь собрано то, что проверено руками на одном стенде: переход с `llama.cpp` и HDD на движки [Strata](https://github.com/Niko1221/Strata) и [Basalt](https://github.com/jesdga95/basalt) на NVMe, подбор параметров под 8 ГБ видеопамяти и 48 ГБ ОЗУ, настройка агентской среды `pi` на 128K и 256K контекста и результаты реальных кодовых задач.

## Главные выводы по 19 тестам (TL;DR)

Подробный разбор паттернов и чек-лист настройки вынесены в [docs/conclusions.md](docs/conclusions.md). Коротко:

- **Повседневный профиль на Windows с Vision + LoRA (upstream Basalt `55b688b`, Тесты 18–20):** нативная сборка upstream (куда перенесли runtime LoRA на базе `basalt-qwen4-lora`) одновременно поддерживает изображения и LoRA на одном сервере (`qwen4-local` и `qwen4-open` на `127.0.0.1:8091`). По итогам 14 прогонов выбран профиль [daily](configs/daily/daily.json) (`256K`, `MTP spec=4`, `kv=nvfp4`, `--ple-io direct`, `vision=dynamic`): старт ~22 с, **16,2 ГиБ** свободной RAM, сохранение prefix cache при переключении база ↔ LoRA (`33 343 / 33 371` токенов, `TTFT ~0,3 с`) и 100% точность на метках и PNG вплоть до **227,8K** контекста. В живом агентном прогоне [Теста 20](tests/20-basalt-vision-dashboard/REPORT.md) (122 хода, **38 изображений** в истории, пик **136,9K**, `OpenUncensored`) модель держала медиану **`110,2 tok/s`** (пик **`155,6 tok/s`**, `pcie=0.0%`) и сама глазами нашла и исправила 4 класса визуальных дефектов на скриншотах.
- **Рабочая связка на 8 ГБ VRAM + 48 ГБ RAM:** `Basalt v0.7.3` (`B5`: 256K, `NVFP4`, `DFlash 2`, `--ple-io ram`) + `pi 1.9.0` + LSP (`gopls`/`rust-analyzer`) + `thinking: medium`. Дает стабильные `78-87 tok/s` до `180K+` контекста, `26 с` холодный старт и `3 600-5 780 tok/s` prefill (главный драйвер скорости на 8 ГБ VRAM не длина контекста `r = -0.0689`, а принятие `DFlash 2` `r = 0.7991`). Для короткой русской прозы и чуть более быстрого decode на длинном коде остается `Strata A5` (`86.5 tok/s`).
- **Runtime LoRA на 8 ГБ VRAM (форк [basalt-qwen4-lora](https://github.com/ReGo2552/basalt-qwen4-lora), Тест 16):** нативная сборка под Windows (`48 ГБ RAM`, `--ple-io ram`, `--lora-vram-mib 4`, коалесцированный routed LoRA `B`, сохранение живого состояния `DFlash 2`) снимает просадку 256K полностью: `0` экспертов на SSD, `1 338` слотов в VRAM, `2 070 tok/s` prefill и `92.5-112.6 tok/s` decode на 32.5K диалоге (`TTFT 0.35-0.36 с`) с `OpenUncensored` (в WSL2 на 23 GiB RAM остаётся оптимумом `128K + MTP`, `74-114 tok/s`).
- **Где локальная Qwen4-35B-A3B реально заменяет облако:** greenfield и brownfield разработка до ~20K LOC на Go, Rust, TypeScript, C, Python и Docker Compose, когда у агента есть компилятор, линтер, юнит-тесты и живой запуск (переход с `OpenCode 128K high` на `pi 256K + gopls + medium` ускорил brownfield в 4x при 4.5x большем объеме кода).
- **Где нужна обязательная проверка человеком:** статистика и Data Science без vision (тихие логические баги без исключений вроде `fillna(-1) <= 3`, тавтология теста FL, парадокс Симпсона), непроверяемый в рантайме код (модуль `blk-mq` без `insmod` в QEMU -> kernel panic) и визуализация графиков без vision (`nan` в heatmap, наезды легенд, пустые силуэты).
- **Главное практическое правило для аналитики:** заставляйте модель генерировать `REPORT.md` программно из `output/metrics/` (Тест 14) и проверять инварианты через `assert`. Ручные markdown-выводы после `exit 0` модель склонна писать "из памяти", противореча собственным таблицам (Тесты 11 и 12).

## Стенд

| Компонент | Конфигурация |
|---|---|
| GPU | NVIDIA GeForce RTX 5060 (8151 MiB VRAM, Blackwell `sm_120`, драйвер `621.24`) |
| CPU | AMD Ryzen 5 5600 (6 ядер / 12 потоков, AVX2) |
| RAM | 48 GB DDR4 (47.93 GiB доступно ОС) |
| Накопитель | NVMe SSD 1 TB (до переноса модель лежала на SATA HDD) |
| ОС | Windows 11 + WSL2 Ubuntu 24.04 |
| Модели | `Qwen4-35B-A3B-UD-IQ4_XS` (Unsloth GGUF, ~32 ГБ) и `Qwen4-35B-A3B-NVFP4.basalt` (32.02 GiB) |
| Движки | Strata `0.2.29` (`strata-q4-lite 0.1.77` CUDA 13), Basalt `v0.7.3` (Blackwell `sm_120`, CUDA 13), `llama.cpp` `b12995` |
| Агенты | `pi` (`@earendil-works/pi-coding-agent`, OpenAI API `http://127.0.0.1:8080/v1`, `gopls`), OpenCode |

## Что изменилось после перехода на Strata, Basalt и NVMe

| Метрика | `llama.cpp` (HDD) | Strata (NVMe + тюнинг) | Basalt `v0.7.3` (`NVFP4`, `DFlash 2`) |
|---|---|---|---|
| Генерация на коротких запросах | ~38-42 tok/s | 101.7-106.2 tok/s (`128K`), 80.0 (`256K`) | 97.1-97.8 tok/s (Go-код), 66-74 tok/s (RU проза) |
| Холодный prefill на длинном промпте | n/a (лимит 32K) | 1 493-1 694 tok/s (`38.6K`) | 4 326-5 782 tok/s (`55.2K`, в 2.9-3.7x быстрее) |
| Рабочий контекст | 32K | 128K (`int8`) и 256K (`q4_0`) | 128K и 256K (`nvfp4`, `1 292` слота в VRAM) |
| Холодный старт сервера | ~3.5 мин | ~46 с (полная загрузка в RAM) | 26 с (`17.9 с` веса + PLE в RAM) |
| Длинный агентный прогон | не влезал в 32K | `pi` 256K: медиана 86.5 tok/s до 243.9K, 98.77% cache reuse | `pi` 256K (Rust): медиана 78.3 tok/s до 177.1K, 0 компакций, 3 631 tok/s prefill |

В Strata основной прирост дали два решения. Первое: параметр `STRATA_RAM_KEEP_GIB=4`. При дефолтном резерве 8 GiB движок не загружал 10.7 GiB PLE-таблицу в оперативную память и читал её с SSD, из-за чего скорость держалась около 74.5 tok/s. После снижения резерва до 4 GiB в RAM поместились и 16.25 GiB экспертов, и 10.7 GiB PLE-таблица (`--ple-io ram`), скорость выросла до 93.5-106.2 tok/s, а свободными остались 6-7 ГБ ОЗУ.

Второе: на 8-12 ГБ VRAM для Strata выгоднее использовать GGUF `UD-IQ4_XS`, а не нативные пакеты `.strata`. Пакет `Compact` (~2.13 бита на вес) теряет около 4-5% качества на тестах и тратит примерно вдвое больше токенов на рассуждения. Пакет `Balanced` (22.6 ГБ) рассчитан на карты от 24 ГБ VRAM, а при выгрузке экспертов в RAM на 12 ГБ карте падает до 27-38 tok/s. Сборка `UD-IQ4_XS` через `strata` + `iq_pack` сохраняет 4-битное качество (`top-1 97.05%`, `KL 0.0207` по замерам в репозитории Strata) и выдаёт на RTX 5060 90-106 tok/s.

Переход на Basalt `v0.7.3` с паком `Qwen4-35B-A3B-NVFP4.basalt` дал в 2.9-3.7 раза более быстрый холодный prefill (`4 326-5 782 tok/s` на 55.2K токенов), старт за 26 с и `1 292` слота экспертов в 8 ГБ VRAM на 256K (`97.1 tok/s` на Go-коде с `DFlash 2`), но на короткой русской прозе Strata всё ещё быстрее (`85-101` против `66-74 tok/s`). Подробный разбор в [Тесте 08](tests/08-basalt-vs-strata-8gb/REPORT.md).

## Содержание репозитория

Документация:
- [docs/uncensored-quickstart.md](docs/uncensored-quickstart.md): короткая памятка по локальному запуску Qwen4 с анцензурным LoRA (`OpenUncensored` / `nchapman`) на Windows и подключению к `pi`.
- [docs/conclusions.md](docs/conclusions.md): глобальные выводы по всем 19 тестам, матрица сильных/слабых сторон и практический чек-лист работы с локальной моделью.
- [docs/hardware-and-setup.md](docs/hardware-and-setup.md): выбор квантизации, раскладка на NVMe, установка Strata на второй диск через `STRATA_DATA_DIR`, подключение `pi` на 128K и мониторинг.
- [docs/llama-vs-strata-benchmarks.md](docs/llama-vs-strata-benchmarks.md): полные таблицы серий `F1-F5` и `A1-A5`, влияние `STRATA_RAM_KEEP_GIB`, `kv-grow`, `kv-resident`, `int8` против `q4_0` и `MTP` против отключения `MTP`.
- [docs/troubleshooting.md](docs/troubleshooting.md): ошибки, которые реально вылезли при настройке (`strata models import`, `--prefill-head-alias`, скачивание MTP, компакция в `pi`, UTF-8 BOM в PowerShell 5.1), и способы их обхода.

Скрипты и конфиги:
- [configs/daily/](configs/daily/), [configs/launchers/qwen-day.ps1](configs/launchers/qwen-day.ps1), [configs/pi/qwen-day.ts](configs/pi/qwen-day.ts): повседневные профили upstream Basalt `55b688b` (`daily`, `text`, `light`, порт `8091`), команды `qwen-day` / `qwen-day-lora` и расширение `pi` с переключением `/day base` ↔ `/day open` и поддержкой PNG.
- [configs/launchers/qwen4-basalt.ps1](configs/launchers/qwen4-basalt.ps1): лаунчер для Basalt `v0.7.3` (по умолчанию профиль `B5`: 256K, `kv=nvfp4`, `kv-resident=20480`, `DFlash 2`, PLE в RAM, автоподключение CUDA 13 DLL из `.venv`).
- [configs/launchers/qwen4-basalt-lora.ps1](configs/launchers/qwen4-basalt-lora.ps1): нативный Windows-лаунчер для `basalt-qwen4-lora` (256K, `--ple-io ram`, `--lora-vram-mib 4`, `DFlash 2`/`MTP`, автозагрузка `OpenUncensored` / `nchapman` / `trial-14`).
- [configs/launchers/qwen4-basalt-lora.sh](configs/launchers/qwen4-basalt-lora.sh): WSL2-лаунчер для форка `basalt-qwen4-lora` с автозагрузкой адаптера (`OpenUncensored` / `nchapman` / `trial-14`), 128K/256K и `MTP`/`DFlash 2`.
- [configs/launchers/qwen4-strata-agent.ps1](configs/launchers/qwen4-strata-agent.ps1): агентный профиль Strata (128K, `kv=int8`, `kv-resident=32768`, `MTP on`, `STRATA_RAM_KEEP_GIB=4`). Поддерживает флаги `-Context 256k -KV q4_0`, `-NoMtp`, `-Effort`, `-Tui`.
- [configs/launchers/qwen4-strata-fast.ps1](configs/launchers/qwen4-strata-fast.ps1): быстрый профиль Strata для коротких вопросов по коду (32K, `kv=q4_0`, `kv-grow=on`, `MTP on`, `STRATA_RAM_KEEP_GIB=4`).
- [configs/launchers/qwen4-llamacpp-go.ps1](configs/launchers/qwen4-llamacpp-go.ps1): запасной лаунчер под `llama.cpp` (32K, ~40-42 tok/s).
- [configs/launchers/setup-strata-ssd.ps1](configs/launchers/setup-strata-ssd.ps1): скрипт переноса GGUF на NVMe с сохранением бэкапа, установки Strata и первого запуска с загрузкой CUDA 13 движка и MTP-драфтера.
- [configs/pi/](configs/pi/): примеры `models.example.json` (Strata + Basalt на 256K) и `settings.example.json` для `pi`.
- [configs/prompts/go-system-prompt.md](configs/prompts/go-system-prompt.md): системный промпт под Go 1.22+.

## Сводка всех 19 тестов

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
| 18 | [Vision + LoRA](tests/18-basalt-vision-multimodal/REPORT.md) | Basalt / pi | bench | 33.1K | см. отчёт | База 9/9. Форк отклоняет PNG с LoRA, upstream с адаптером 8/9 после рестарта |
| 19 | [Повседневные профили Windows](tests/19-windows-daily-profiles/REPORT.md) | Upstream Basalt `55b688b` / `pi` | bench | 227.8K (PNG+LoRA) | 107-168 tok/s (32K) | Профиль `daily`: `MTP spec=4`, `kv=nvfp4`, `ple-io=direct`, `vision=dynamic` (`16.2 ГиБ` RAM, 100% точность на `227K`) |
| 20 | [Vision + LoRA дашборд](tests/20-basalt-vision-dashboard/REPORT.md) ([app](tests/20-basalt-vision-dashboard/app/)) | Upstream `daily` (`OpenUncensored`) / `pi` | 13.71 мин | 136.9K (38 PNG, 0 комп.) | 110.2 tok/s (пик 155.6) | Замкнутый Vision-QA в headless Chromium: нашла и починила 4 визуальных бага на `v1→v2`; на `v2` остался скролл таблицы на `1440px` |

Сырые данные бенчмарков:
- [data/bench-fast-f1-f5.json](data/bench-fast-f1-f5.json)
- [data/bench-agent-a1-a5.json](data/bench-agent-a1-a5.json)
- [data/bench-go-effort.json](data/bench-go-effort.json)
- [data/bench-basalt-vs-strata.json](data/bench-basalt-vs-strata.json)
- [data/bench-basalt-lora-prefix-cache.json](data/bench-basalt-lora-prefix-cache.json)
- [data/bench-basalt-lora-windows.json](data/bench-basalt-lora-windows.json)
- `data/bench-vision-*.json` (12 прогонов Теста 18) и `data/bench-daily-*.json` (15 прогонов Теста 19)

## Быстрый запуск

Повседневный режим на нативном Windows upstream Basalt `55b688b` (`256K`, `MTP`, `kv=nvfp4`, `ple-io=direct`, `vision=dynamic`, база + `OpenUncensored` в одном сервере на `127.0.0.1:8091`):

```powershell
. .\configs\launchers\qwen-day.ps1
qwen-day          # автостарт сервера + pi на базе (внутри /day open для LoRA)
qwen-day-lora     # тот же сервер + pi на OpenUncensored (поддерживает PNG)
qwen-day-stop     # остановка сервера и освобождение VRAM
```

На Strata (128K/256K, `UD-IQ4_XS`):

```powershell
.\configs\launchers\qwen4-strata-agent.ps1 -ModelDir "G:\models\Qwen4-35B-A3B-UD-IQ4_XS" -StrataDataDir "G:\Strata" -Tui
pi --model strata/qwen4-35b-a3b-ud-iq4_xs
```

На Basalt `v0.7.3` (256K, `NVFP4` + `DFlash 2`, профиль `B5`):

```powershell
.\configs\launchers\qwen4-basalt.ps1
pi --model basalt/qwen4-35b-a3b-nvfp4
```

На нативном Windows с форком `basalt-qwen4-lora` и анцензурным адаптером (256K + `DFlash 2` + `--ple-io ram` + `--lora-vram-mib 4`, 0 на SSD, 92-113 tok/s):

```powershell
.\configs\launchers\qwen4-basalt-lora.ps1
```

## Что планирую протестировать дальше

- `17-uncensored-lora-pi`: практическая проверка адаптеров (`OpenUncensored`, `nchapman`, `trial-14`) против базы в `pi` (отказы/цензура + сохранение качества кодинга и tool calling).
