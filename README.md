# Qwen4-35B-A3B на 8 GB VRAM (RTX 5060 + 48 GB RAM)

> [English version: README_EN.md](README_EN.md) | [Живая веб-презентация модели (создана самой Qwen4 по правилам antislop): rego2552.github.io/qwen4-showcase](https://rego2552.github.io/qwen4-showcase/)

Лабораторный журнал с замерами, скриптами запуска, разбором ошибок и агентными тестами модели Qwen4-35B-A3B (`Unsloth UD-IQ4_XS`) на домашнем ПК с видеокартой на 8 ГБ.

Здесь собрано то, что проверено руками на одном стенде: переход с `llama.cpp` и HDD на движок [Strata](https://github.com/Niko1221/Strata) и NVMe, подбор параметров под 8 ГБ видеопамяти и 48 ГБ ОЗУ, настройка агентской среды `pi` на 128K контекста и результаты реальных кодовых задач.

## Стенд

| Компонент | Конфигурация |
|---|---|
| GPU | NVIDIA GeForce RTX 5060 (8151 MiB VRAM, Blackwell `sm_120`, драйвер `621.24`) |
| CPU | AMD Ryzen 5 5600 (6 ядер / 12 потоков, AVX2) |
| RAM | 48 GB DDR4 (47.93 GiB доступно ОС) |
| Накопитель | NVMe SSD 1 TB (до переноса модель лежала на SATA HDD) |
| ОС | Windows 11 |
| Модель | `Qwen4-35B-A3B-UD-IQ4_XS` (Unsloth GGUF, 2 шарда, ~32 ГБ) |
| Движки | Strata `0.2.29` (Terminal `0.1.78`, `strata-q4-lite 0.1.77` CUDA 13) и `llama.cpp` `b12995` |
| Агент | `pi` (`@earendil-works/pi-coding-agent`, OpenAI API `http://127.0.0.1:8080/v1`) |

## Что изменилось после перехода на Strata и NVMe

| Метрика | `llama.cpp` (HDD) | Strata (NVMe + тюнинг) |
|---|---|---|
| Генерация на коротких запросах | ~38-42 tok/s | 101.7-106.2 tok/s |
| Генерация при контексте 38.6K | n/a (лимит 32K) | 103.2 tok/s (`128K`, `int8`) |
| Рабочий контекст | 32K | 128K (спецрежим до 256K) |
| Холодный старт сервера | ~3.5 мин | ~46 с (полная загрузка в RAM) |
| Агентный прогон на 125 ходов | не влезал в 32K | медиана 85.5 tok/s, пик 124 307 токенов, 99.87% cache reuse, 81.5% MTP accept |

Две вещи дали основной прирост. Первая: параметр `STRATA_RAM_KEEP_GIB=4`. При дефолтном резерве 8 GiB движок не загружал 10.7 GiB PLE-таблицу в оперативную память и читал её с SSD, из-за чего скорость держалась около 74.5 tok/s. После снижения резерва до 4 GiB в RAM поместились и 16.25 GiB экспертов, и 10.7 GiB PLE-таблица (`--ple-io ram`), скорость выросла до 93.5-106.2 tok/s, а свободными остались 6-7 ГБ ОЗУ.

Вторая: на 8-12 ГБ VRAM для Strata выгоднее использовать GGUF `UD-IQ4_XS`, а не нативные пакеты `.strata`. Пакет `Compact` (~2.13 бита на вес) теряет около 4-5% качества на тестах и тратит примерно вдвое больше токенов на рассуждения. Пакет `Balanced` (22.6 ГБ) рассчитан на карты от 24 ГБ VRAM, а при выгрузке экспертов в RAM на 12 ГБ карте падает до 27-38 tok/s. Сборка `UD-IQ4_XS` через `strata` + `iq_pack` сохраняет 4-битное качество (`top-1 97.05%`, `KL 0.0207` по замерам в репозитории Strata) и выдаёт на RTX 5060 90-106 tok/s.

## Содержание репозитория

Документация:
- [docs/hardware-and-setup.md](docs/hardware-and-setup.md): выбор квантизации, раскладка на NVMe, установка Strata на второй диск через `STRATA_DATA_DIR`, подключение `pi` на 128K и мониторинг.
- [docs/llama-vs-strata-benchmarks.md](docs/llama-vs-strata-benchmarks.md): полные таблицы серий `F1-F5` и `A1-A5`, влияние `STRATA_RAM_KEEP_GIB`, `kv-grow`, `kv-resident`, `int8` против `q4_0` и `MTP` против отключения `MTP`.
- [docs/troubleshooting.md](docs/troubleshooting.md): ошибки, которые реально вылезли при настройке (`strata models import`, `--prefill-head-alias`, скачивание MTP, компакция в `pi`, UTF-8 BOM в PowerShell 5.1), и способы их обхода.

Скрипты и конфиги:
- [configs/launchers/qwen4-strata-agent.ps1](configs/launchers/qwen4-strata-agent.ps1): агентный профиль (128K, `kv=int8`, `kv-resident=32768`, `MTP on`, `STRATA_RAM_KEEP_GIB=4`). Поддерживает флаги `-Context 256k -KV q4_0`, `-NoMtp`, `-Effort`, `-Tui`.
- [configs/launchers/qwen4-strata-fast.ps1](configs/launchers/qwen4-strata-fast.ps1): быстрый профиль для коротких вопросов по коду (32K, `kv=q4_0`, `kv-grow=on`, `MTP on`, `STRATA_RAM_KEEP_GIB=4`).
- [configs/launchers/qwen4-llamacpp-go.ps1](configs/launchers/qwen4-llamacpp-go.ps1): запасной лаунчер под `llama.cpp` (32K, ~40-42 tok/s).
- [configs/launchers/setup-strata-ssd.ps1](configs/launchers/setup-strata-ssd.ps1): скрипт переноса GGUF на NVMe с сохранением бэкапа, установки Strata и первого запуска с загрузкой CUDA 13 движка и MTP-драфтера.
- [configs/pi/](configs/pi/): примеры `models.json` и `settings.json` для `pi`.
- [configs/prompts/go-system-prompt.md](configs/prompts/go-system-prompt.md): системный промпт под Go 1.22+.

Отчёты по тестам:
- [tests/01-go-single-turn/REPORT.md](tests/01-go-single-turn/REPORT.md): одиночные вопросы по Go с проверкой `go build`, `go vet`, подсчётом китайских символов и сравнением `effort=low (2048)` против `effort=high (4096)`.
- [tests/02-agent-wavelab-128k/REPORT.md](tests/02-agent-wavelab-128k/REPORT.md): агентный стресс-тест на 128K, в котором `pi` + Qwen4 с нуля собрали веб-симулятор WaveLab (React 19, TypeScript, Vite, Vitest, HTML5 Canvas, Web Audio API: 42 файла, 82 теста), а затем правили найденные в браузере баги по пользовательскому описанию без подсказок по коду. Исходники лежат в [tests/02-agent-wavelab-128k/app/](tests/02-agent-wavelab-128k/app/).
- [tests/03-devops-private-repo/REPORT.md](tests/03-devops-private-repo/REPORT.md): повседневная DevOps-задача (упаковка 647-строчного `.cmd`/PowerShell/Node.js-скрипта с рабочего стола в чистый приватный репозиторий GitHub + `.gitattributes` + README за 15 ходов / 82 с) и инженерное код-ревью с разбором сильных сторон и утечки иноязычных токенов в русской прозе.
- [tests/04-kuzbass-smog-ml-go/REPORT.md](tests/04-kuzbass-smog-ml-go/REPORT.md): оффлайновая сквозная система «Чёрное небо Кузбасса» (Python ML + Go инференс 418 деревьев LightGBM на stdlib + встроенный Web UI) на 137 280 реальных почасовых наблюдениях по 4 городам Кузбасса за 2023-2026 годы. 107 ходов, пик 117 352 токена, медиана 92.5 tok/s, bit-parity Go vs Python `< 1e-4` на 25 векторах и 5/5 слепое исправление браузерных багов с первого прохода. Исходники и артефакты лежат в [tests/04-kuzbass-smog-ml-go/app/](tests/04-kuzbass-smog-ml-go/app/).
- [tests/05-frontend-antislop-showcase/REPORT.md](tests/05-frontend-antislop-showcase/REPORT.md): фронтенд-тест со скиллами `antislop` и автономным деплоем на GitHub Pages. Модель сделала интерактивную презентацию о самой себе по реальным замерам этого репозитория (87 ходов, пик 122 898 токенов, медиана 89.5 tok/s, 100% PASS на `1440px` / `820px` / `390px` в светлой и тёмной темах), сама создала репозиторий [qwen4-showcase](https://github.com/ReGo2552/qwen4-showcase) и подняла живую страницу [rego2552.github.io/qwen4-showcase](https://rego2552.github.io/qwen4-showcase/).
- [tests/06-p2p-e2ee-messenger-go/REPORT.md](tests/06-p2p-e2ee-messenger-go/REPORT.md): крупный системный тест в связке «облачный архитектор (Gemini 4 Neon) -> локальная Qwen4-35B-A3B в OpenCode (WSL2, 128K)». Полностью приватный P2P-мессенджер без серверов на Go (`Argon2id` vault, `Noise_XX`, Signal Double Ratchet с `PN`, атомарная SQLite, оффлайн-outbox, CLI + встроенный Web UI без `innerHTML`): 51 файл, 14 236 строк, 108 тестов, 6/6 закрытых скрытых багов после код-ревью (`skipped_keys` снижен с `1002` до `0`). Суммарно **7.38 ч чистого GPU-времени** (8.0 ч активной работы / 10.0 ч wall-clock), 1 194 запроса, `1.883M` сгенерированных токенов, медиана 83.4 tok/s, 38 компакций — и наглядный разбор, почему на кодовой базе 13-14K строк в окне `128K` модель упирается в циклы компакции и `5.1x` раздувание reasoning (Этап 7 с групповыми чатами отложен под тест на `256K` / LSP). Исходники выложены в [ReGo2552/messenger_qwen4_35b_a3b](https://github.com/ReGo2552/messenger_qwen4_35b_a3b).
- [tests/07-p2p-groups-256k-pi-lsp/REPORT.md](tests/07-p2p-groups-256k-pi-lsp/REPORT.md): прямое продолжение Теста 06 на той же 14.2K-строчной кодовой базе, но после переезда на **`pi 1.9.0` + `pi-lsp-extension` (`gopls`) + Strata `256K q4_0` (`A5`) + `thinking: medium`**. Реализация безсерверных P2P E2EE групповых чатов (криптоядро с `Ed25519`-подписями и ротацией эпох, оффлайн gossip-синхронизация истории между тремя узлами, API/CLI/Web UI, E2E-тест) + раунд багфикса 6 дефектов код-ревью: **`+5 817` net LOC** (итого 63 файла, 20 218 строк, 129 тестов под `-race`), **1 сессия, 1 компакция** (пик **243 917 токенов**), **55.1 мин чистого GPU** (`4.0x` быстрее brownfield-раунда в OpenCode 128K при `4.5x` большем объёме кода), медиана **86.5 tok/s** (даже на `192K–244K` — **83.9 tok/s**, просадка всего 6.3%), `98.77%` cache reuse. Исходники в [ReGo2552/messenger_qwen4_35b_a3b](https://github.com/ReGo2552/messenger_qwen4_35b_a3b).

Сырые данные бенчмарков:
- [data/bench-fast-f1-f5.json](data/bench-fast-f1-f5.json)
- [data/bench-agent-a1-a5.json](data/bench-agent-a1-a5.json)
- [data/bench-go-effort.json](data/bench-go-effort.json)

## Быстрый запуск

```powershell
# 1. Поднять агентный 128K сервер с живым монитором Strata
.\configs\launchers\qwen4-strata-agent.ps1 -ModelDir "G:\models\Qwen4-35B-A3B-UD-IQ4_XS" -StrataDataDir "G:\Strata" -Tui

# 2. Подключить pi (или скопировать configs/pi/models.example.json в ~/.pi/agent/models.json)
strata connect pi --write --url http://127.0.0.1:8080 --model qwen4-35b-a3b-ud-iq4_xs --context 128k

# 3. Запустить агента
pi --model strata/qwen4-35b-a3b-ud-iq4_xs
```

## Что планирую протестировать дальше

- `08-basalt-vs-strata-8gb`: сравнение Basalt (`NVFP4`, DFlash 2 / MTP) против Strata `A3`/`A5` (`UD-IQ4_XS`) на RTX 5060 8 GB + DDR4.
- `09-fullstack-go-strata-monitor`: Go-бэкенд (SSE + опрос `nvidia-smi`) и веб-дашборд для мониторинга локального Strata-сервера.
