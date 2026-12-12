# Qwen4-35B-A3B на 8 GB VRAM (RTX 5060 + 48 GB RAM)

> [English version: README_EN.md](README_EN.md) | [Живая веб-презентация модели (создана самой Qwen4 по правилам antislop): rego2552.github.io/qwen4-showcase](https://rego2552.github.io/qwen4-showcase/)

Лабораторный журнал с замерами, скриптами запуска, разбором ошибок и агентными тестами модели Qwen4-35B-A3B (`Unsloth UD-IQ4_XS` и `NVFP4`) на домашнем ПК с видеокартой на 8 ГБ.

Здесь собрано то, что проверено руками на одном стенде: переход с `llama.cpp` и HDD на движки [Strata](https://github.com/Niko1221/Strata) и [Basalt](https://github.com/jesdga95/basalt) на NVMe, подбор параметров под 8 ГБ видеопамяти и 48 ГБ ОЗУ, настройка агентской среды `pi` на 128K и 256K контекста и результаты реальных кодовых задач.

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
- [docs/hardware-and-setup.md](docs/hardware-and-setup.md): выбор квантизации, раскладка на NVMe, установка Strata на второй диск через `STRATA_DATA_DIR`, подключение `pi` на 128K и мониторинг.
- [docs/llama-vs-strata-benchmarks.md](docs/llama-vs-strata-benchmarks.md): полные таблицы серий `F1-F5` и `A1-A5`, влияние `STRATA_RAM_KEEP_GIB`, `kv-grow`, `kv-resident`, `int8` против `q4_0` и `MTP` против отключения `MTP`.
- [docs/troubleshooting.md](docs/troubleshooting.md): ошибки, которые реально вылезли при настройке (`strata models import`, `--prefill-head-alias`, скачивание MTP, компакция в `pi`, UTF-8 BOM в PowerShell 5.1), и способы их обхода.

Скрипты и конфиги:
- [configs/launchers/qwen4-basalt.ps1](configs/launchers/qwen4-basalt.ps1): лаунчер для Basalt `v0.7.3` (по умолчанию профиль `B5`: 256K, `kv=nvfp4`, `kv-resident=20480`, `DFlash 2`, PLE в RAM, автоподключение CUDA 13 DLL из `.venv`).
- [configs/launchers/qwen4-strata-agent.ps1](configs/launchers/qwen4-strata-agent.ps1): агентный профиль Strata (128K, `kv=int8`, `kv-resident=32768`, `MTP on`, `STRATA_RAM_KEEP_GIB=4`). Поддерживает флаги `-Context 256k -KV q4_0`, `-NoMtp`, `-Effort`, `-Tui`.
- [configs/launchers/qwen4-strata-fast.ps1](configs/launchers/qwen4-strata-fast.ps1): быстрый профиль Strata для коротких вопросов по коду (32K, `kv=q4_0`, `kv-grow=on`, `MTP on`, `STRATA_RAM_KEEP_GIB=4`).
- [configs/launchers/qwen4-llamacpp-go.ps1](configs/launchers/qwen4-llamacpp-go.ps1): запасной лаунчер под `llama.cpp` (32K, ~40-42 tok/s).
- [configs/launchers/setup-strata-ssd.ps1](configs/launchers/setup-strata-ssd.ps1): скрипт переноса GGUF на NVMe с сохранением бэкапа, установки Strata и первого запуска с загрузкой CUDA 13 движка и MTP-драфтера.
- [configs/pi/](configs/pi/): примеры `models.example.json` (Strata + Basalt на 256K) и `settings.example.json` для `pi`.
- [configs/prompts/go-system-prompt.md](configs/prompts/go-system-prompt.md): системный промпт под Go 1.22+.

Отчёты по тестам:
- [tests/01-go-single-turn/REPORT.md](tests/01-go-single-turn/REPORT.md): одиночные вопросы по Go с проверкой `go build`, `go vet`, подсчётом китайских символов и сравнением `effort=low (2048)` против `effort=high (4096)`.
- [tests/02-agent-wavelab-128k/REPORT.md](tests/02-agent-wavelab-128k/REPORT.md): агентный стресс-тест на 128K, в котором `pi` + Qwen4 с нуля собрали веб-симулятор WaveLab (React 19, TypeScript, Vite, Vitest, HTML5 Canvas, Web Audio API: 42 файла, 82 теста), а затем правили найденные в браузере баги по пользовательскому описанию без подсказок по коду. Исходники лежат в [tests/02-agent-wavelab-128k/app/](tests/02-agent-wavelab-128k/app/).
- [tests/03-devops-private-repo/REPORT.md](tests/03-devops-private-repo/REPORT.md): повседневная DevOps-задача (упаковка 647-строчного `.cmd`/PowerShell/Node.js-скрипта с рабочего стола в чистый приватный репозиторий GitHub + `.gitattributes` + README за 15 ходов / 82 с) и инженерное код-ревью с разбором сильных сторон и утечки иноязычных токенов в русской прозе.
- [tests/04-kuzbass-smog-ml-go/REPORT.md](tests/04-kuzbass-smog-ml-go/REPORT.md): оффлайновая сквозная система «Чёрное небо Кузбасса» (Python ML + Go инференс 418 деревьев LightGBM на stdlib + встроенный Web UI) на 137 280 реальных почасовых наблюдениях по 4 городам Кузбасса за 2023-2026 годы. 107 ходов, пик 117 352 токена, медиана 92.5 tok/s, bit-parity Go vs Python `< 1e-4` на 25 векторах и 5/5 слепое исправление браузерных багов с первого прохода. Исходники и артефакты лежат в [tests/04-kuzbass-smog-ml-go/app/](tests/04-kuzbass-smog-ml-go/app/).
- [tests/05-frontend-antislop-showcase/REPORT.md](tests/05-frontend-antislop-showcase/REPORT.md): фронтенд-тест со скиллами `antislop` и автономным деплоем на GitHub Pages. Модель сделала интерактивную презентацию о самой себе по реальным замерам этого репозитория (87 ходов, пик 122 898 токенов, медиана 89.5 tok/s, 100% PASS на `1440px` / `820px` / `390px` в светлой и тёмной темах), сама создала репозиторий [qwen4-showcase](https://github.com/ReGo2552/qwen4-showcase) и подняла живую страницу [rego2552.github.io/qwen4-showcase](https://rego2552.github.io/qwen4-showcase/).
- [tests/06-p2p-e2ee-messenger-go/REPORT.md](tests/06-p2p-e2ee-messenger-go/REPORT.md): системный тест в связке «облачный архитектор (Gemini 4 Neon) -> локальная Qwen4-35B-A3B в OpenCode (WSL2, 128K)». Безсерверный P2P E2EE-мессенджер на Go (`Argon2id` vault, `Noise_XX`, Signal Double Ratchet с `PN`, атомарная SQLite, оффлайн-outbox, CLI + встроенный Web UI без `innerHTML`): 51 файл, 14 236 строк, 108 тестов, 6/6 закрытых скрытых багов после код-ревью (`skipped_keys` снижен с `1002` до `0`). Суммарно 7.38 ч чистого GPU-времени (8.0 ч активной работы, 10.0 ч wall-clock), 1 194 запроса, `1.883M` сгенерированных токенов, медиана 83.4 tok/s, 38 компакций. Отчёт фиксирует, где на кодовой базе 13-14K строк в окне 128K начинаются циклы компакции и `5.1x` раздувание reasoning. Исходники в [ReGo2552/messenger_qwen4_35b_a3b](https://github.com/ReGo2552/messenger_qwen4_35b_a3b).
- [tests/07-p2p-groups-256k-pi-lsp/REPORT.md](tests/07-p2p-groups-256k-pi-lsp/REPORT.md): продолжение Теста 06 на той же 14.2K-строчной кодовой базе после переезда на `pi 1.9.0`, `pi-lsp-extension` (`gopls`), Strata `256K q4_0` (`A5`) и `thinking: medium`. Реализация безсерверных P2P E2EE групповых чатов (криптоядро с `Ed25519`-подписями и ротацией эпох, оффлайн gossip-синхронизация истории между тремя узлами, API/CLI/Web UI, E2E-тест) и раунд багфикса 6 дефектов код-ревью: `+5 817` net LOC (итого 63 файла, 20 218 строк, 129 тестов под `-race`), 1 сессия, 1 компакция (пик 243 917 токенов), 55.1 мин чистого GPU (в 4.0x быстрее brownfield-раунда в OpenCode 128K при 4.5x большем объёме кода), медиана 86.5 tok/s (83.9 tok/s на 192K-244K, просадка 6.3%), 98.77% cache reuse. Исходники в [ReGo2552/messenger_qwen4_35b_a3b](https://github.com/ReGo2552/messenger_qwen4_35b_a3b).
- [tests/08-basalt-vs-strata-8gb/REPORT.md](tests/08-basalt-vs-strata-8gb/REPORT.md): прямое сравнение Basalt `v0.7.3` (`Qwen4-35B-A3B-NVFP4.basalt`, `DFlash 2`, `--kv nvfp4`) и Strata `A3`/`A5` (`UD-IQ4_XS`, `MTP`) на RTX 5060 8 GB + 48 GB RAM. Настройка Windows-релиза без Visual Studio и CUDA Toolkit (через `.venv` пакеты `nvidia-cuda-runtime` и `nvidia-cublas`), 26 с старт, 1 292 слота экспертов в 8 ГБ VRAM на 256K, `4 326-5 782 tok/s` холодный prefill на 55.2K токенов (в 2.9-3.7x быстрее Strata), `97.1-97.8 tok/s` на Go-коде, `66-74 tok/s` на русской прозе и подключение к `pi`.
- [tests/09-basalt-rust-tanks-256k/REPORT.md](tests/09-basalt-rust-tanks-256k/REPORT.md): первый полноценный агентный прогон на Basalt `v0.7.3` (`B5`, 256K, `NVFP4`, `DFlash 2`) в `pi` с `rust-analyzer` (WSL2). С нуля за один проход без ручных правок собрана терминальная игра «Танчики» на Rust (`ratatui` + `crossterm`, 22 файла, 4 492 строки, 42/42 `cargo test`, `clippy -D warnings`, `fmt --check`, 0 `unsafe` и runtime-`unwrap`, бинарник 735.6 КБ). Телеметрия: 86 ходов, 0 компакций, пик 177.1K токенов, 28.99 мин GPU (prefill 4.9%, `3 631 tok/s` на 156K), медиана decode 78.3 tok/s, плюс честный аудит 4 геймплейно-визуальных недочётов первого прохода. Исходники в [tests/09-basalt-rust-tanks-256k/app/](tests/09-basalt-rust-tanks-256k/app/).
- [tests/10-everyday-university-labs-basalt/REPORT.md](tests/10-everyday-university-labs-basalt/REPORT.md): повседневный учебный сценарий на Basalt `v0.7.3` (`B5`) в `pi` без подсказок в промпте: 5 лабораторных работ по ОС и UNIX (C мониторы, TCP + `pselect` + `SIGHUP`, POSIX `build.sh`, Docker + `flock` на 50 контейнерах, C++ SHA-1 и hardlinks) по живым HTML-страницам и PDF-презентациям преподавателя (`curl` + `pdftotext`). Суммарно 187 ходов, 23.53 мин GPU (prefill 6.1%), медиана 81.3 tok/s, 0 компакций, 4 из 5 работ готовы к сдаче сразу, плюс разбор привычки пропускать PDF-ссылки и история 10-минутной отладки `pselect` через `objdump libc.so.6` и исходники ядра Linux.
- [tests/11-f1-data-analysis-basalt/REPORT.md](tests/11-f1-data-analysis-basalt/REPORT.md): автономный анализ и визуализация полной истории Формулы-1 (F1DB `v2026.23.0`, 1950-2026, 71 МБ SQLite, 31 таблица) на Basalt `v0.7.3` (`B5`) в `pi` без vision и без подсказок по схеме. За 1 промпт (121 ход, 0 компакций, пик 144.3K, 18.81 мин GPU, медиана 80.7 tok/s) собран детерминированный пайплайн (1 407 LOC Python, 20.9 с с нуля, 27 метрик, 11 PNG, 4.8 МБ Plotly HTML-дашборд, 11 автопроверок), плюс независимый аудит 7 методологических ошибок (тавтология в тесте быстрого круга, парадокс Симпсона в домашнем ГП, артефакт порога `n >= 300`, сломанная шкала очков) и визуальный разбор дефектов графиков без vision. Исходники и отчет модели в [tests/11-f1-data-analysis-basalt/app/](tests/11-f1-data-analysis-basalt/app/).
- [tests/12-iad-ml-labs-basalt/REPORT.md](tests/12-iad-ml-labs-basalt/REPORT.md): автономный пакетный прогон 4 лабораторных по ML/Data Science в Jupyter (`pi -p` + Basalt `v0.7.3` `B5` без vision, 4 свежие сессии): EDA, предобработка + PCA, кластеризация геоданных (K-Means/Agglomerative/DBSCAN + GeoJSON) и классификация 7 моделями с `GridSearchCV`. Суммарно 32.1 мин wall-clock (20.61 мин GPU, 178 запросов, 0 компакций, пик 62.2K, медиана 86.5 tok/s, 4/4 ноутбука чисто перепрогоняются через `nbconvert --execute`), плюс разбор сквозной проблемы "слепых" markdown-выводов и тихих багов (`fillna(-1) <= 3` в ЛР4, `fit_predict` вместо `inertia_` и пустые силуэты в ЛР3). Очищенные ноутбуки в [tests/12-iad-ml-labs-basalt/notebooks/](tests/12-iad-ml-labs-basalt/notebooks/).
- [tests/13-os-unix-kernel-labs-basalt/REPORT.md](tests/13-os-unix-kernel-labs-basalt/REPORT.md): продолжение Теста 10 в автономном батче (`pi -p` + Basalt `v0.7.3` `B5`, 4 свежие сессии без подсказок про QEMU): 3 модуля ядра Linux (`/proc/tsulab`, `workqueue`, блочный имитатор `/dev/zero` на `blk-mq`) и горизонтально масштабируемый микросервис (`nginx` + `redis` + Python stdlib workers в Docker Compose). Суммарно 11.66 мин GPU (159 ходов, 0 компакций, пик 40.9K, медиана 85.4 tok/s, 3/3 PDF прочитаны), 3 из 4 работ готовы (`unix_lab4` проверен вживую на 3 и 5 репликах), модель сама придумала сборку `.ko` через `apt-get download` + `dpkg-deb -x` без `sudo`, но не догадалась про QEMU, пропустив kernel panic в `unix_lab5` и зависнув на `md5sum /dev/zero`. Исходники в [tests/13-os-unix-kernel-labs-basalt/app/](tests/13-os-unix-kernel-labs-basalt/app/).
- [tests/14-lab-logs-analytics-basalt/REPORT.md](tests/14-lab-logs-analytics-basalt/REPORT.md): анализ собственных логов лаборатории (`674 КБ` `basalt_engine.log`, 4 JSON бенчмарков, 16 JSONL-сессий `pi` из Тестов 07 и 09-13) в автономной сессии `pi -p` на Basalt `v0.7.3` `B5` без vision. Лучший дата-аналитический прогон серии: 65 ходов, 1 ошибка тула, 0 компакций, пик 103.8K, 12.36 мин GPU (13.8 мин wall-clock), медиана 78.5 tok/s; 100% точный парсинг 748/748 запросов, программная генерация `REPORT.md` и 12 PNG + 4.9 МБ Plotly HTML-дашборда за 4.6 с с нуля, сильная гипотеза про DFlash 2 на коротких `toolCall`-всплесках (`p = 2.24e-06`, `r = 0.7991` с decode `tok/s`) и 9-10 чистых графиков из 12. Исходники и отчет модели в [tests/14-lab-logs-analytics-basalt/app/](tests/14-lab-logs-analytics-basalt/app/).

Сырые данные бенчмарков:
- [data/bench-fast-f1-f5.json](data/bench-fast-f1-f5.json)
- [data/bench-agent-a1-a5.json](data/bench-agent-a1-a5.json)
- [data/bench-go-effort.json](data/bench-go-effort.json)
- [data/bench-basalt-vs-strata.json](data/bench-basalt-vs-strata.json)

## Быстрый запуск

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

## Что планирую протестировать дальше

- `15-basalt-vision-multimodal`: проверка встроенного `--vision dynamic` в Basalt `v0.7.3` (скорость и точность самопроверки графиков и скриншотов интерфейса на 8 ГБ VRAM).
- `16-fullstack-go-strata-monitor`: Go-бэкенд (SSE + опрос `nvidia-smi`) и веб-дашборд для мониторинга локального Strata/Basalt-сервера.
