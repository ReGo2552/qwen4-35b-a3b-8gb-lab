# Тест 16. Basalt runtime LoRA + prefix cache: честное сравнение 128K vs 256K и MTP vs DFlash 2

Замер форка [basalt-qwen4-lora](https://github.com/ReGo2552/basalt-qwen4-lora) (ветка `main`, коммит `a8128f7`) с возвращенным generation-isolated prefix cache для `Qwen4-35B-A3B-NVFP4.basalt` на RTX 5060 8 ГБ (WSL2, ~23 GiB RAM).

Сырые данные: [bench-basalt-lora-prefix-cache.json](../../data/bench-basalt-lora-prefix-cache.json) | Скрипт: [bench.py](bench.py) | Лаунчер: [qwen4-basalt-lora.sh](../../configs/launchers/qwen4-basalt-lora.sh)

---

## Короткий итог

1. **Prefix cache в LoRA-режиме полностью решил проблему повторных ходов:** на диалоге ~33K токенов тёплый ход переиспользует `32 758-33 051` токенов и отвечает за **TTFT 0.34-0.40 с** вместо `~31 с` холодного пересчета (ускорение >80x).
2. **При правильном авто-размещении экспертов накладные расходы LoRA на decode практически отсутствуют:** на `128K + MTP` адаптер `OpenUncensored` (`r=2`, 26 routed-слоёв) выдаёт **73.8-86.6 tok/s** на коротких запросах и **82.4-113.5 tok/s** на 32.5K диалоге (не медленнее базы).
3. **Лучший профиль для запуска анцензурного адаптера в WSL2: `128K + --drafter mtp --spec 4 --prompt-cache 6`.** В 23 GiB памяти WSL2 он укладывает всех экспертов в VRAM+RAM (**0 экспертов на SSD**), тогда как `DFlash 2` выталкивает `309` экспертов на SSD, а `256K` сбрасывает на SSD `905-1 296` экспертов (1.5-2.1 GiB) и теряет **25-35% скорости** на длинном контексте и **35-55%** на коротком старте.
4. **Почему ранние замеры с `--expert-cache 1400/1500 --adapt-swaps 0` показывали 45-56 tok/s:** отключение адаптивных свопов обрушивает hit rate VRAM-кэша экспертов с `58-69%` до `9.6-13.8%`. Эти флаги предназначены только для диагностических проверок воспроизводимости, но не для работы.

---

## Стенд и методика

- **Железо:** RTX 5060 8151 MiB (`sm_120`, драйвер `621.24`), Ryzen 5 5600 (AVX2), 48 GB DDR4 (WSL2 Ubuntu 24.04 видит ~23 GiB RAM), NVMe SSD 1 TB.
- **Сборка:** `basalt-qwen4-lora` коммит `a8128f73ee6c2273995d4e871315cd97537c1335` (`Release`, CUDA 13.2), пак `Qwen4-35B-A3B-NVFP4.basalt`.
- **Общие флаги всех профилей:** `--max-running 1 --kv nvfp4 --kv-resident 20480 --ple-io direct --pool-workers 4 --prompt-cache 6`, автоматическое размещение экспертов (кроме явного контроля `--expert-cache 1400 --adapt-swaps 0`).
- **Адаптеры:**
  - `OpenUncensored` (`r=2`, 26 routed-слоёв): `1.73 MiB` ordinary + `130.0 MiB` routed (FP32 mapped host).
  - `nchapman` (`r=2`, 31 routed-слой): `2.06 MiB` ordinary + `155.0 MiB` routed (впритык к потолку `160 MiB`).
  - `trial-14` (`r=50`, 0 routed-слоёв): `66.4 MiB` ordinary в VRAM (контроль стоимости обычного LoRA без routed-экспертов).
- **Нагрузка:** `temperature=0.0`, `enable_thinking=False`, 256 выходных токенов на запрос. Пять запросов на адаптер: короткий Go (`LRU + TTL`), короткий RU (`KV-кэш + NVFP4`), и 3-ходовый диалог на ~32.5K токенов (`T1` холодный `32 503` ток., `T2` тёплый `32 758` из кэша + `38` новых, `T3` тёплый `33 051` из кэша + `37` новых).
- Метрики снимались напрямую из `engine.log` Basalt (`prefill_tps`, `decode_tps`, `draft_pct`, `expert_hit_pct`) и по таймеру SSE-клиента (`ttft_s`, `total_s`), с проверкой заголовка `X-LoRA-Generation`.

---

## Сводная таблица замеров (6 профилей)

| Профиль (WSL2) | Адаптер (`X-LoRA-Gen`) | Размещение / SSD overflow | Short Go | Short RU | 32.5K T1 cold (prefill / dec) | 32.5K T2 warm (TTFT / dec) | 32.5K T3 warm (TTFT / dec) |
|---|---|---|---:|---:|---:|---:|---:|
| `128K DFlash 2` (без `--lora-root`) | `base` (none) | 4.3G VRAM, 13.2G RAM (197 exp / 0.3G SSD) | 64.3 t/s | 59.6 t/s | 1 034 / 72.3 t/s | 0.40s / 83.1 t/s | 0.49s / 105.8 t/s |
| `128K DFlash 2` (`--lora-root`, auto) | `base` (none) | 4.3G VRAM, 11.8G RAM (309 exp / 0.5G SSD) | 50.1 t/s | 61.3 t/s | 1 048 / 72.9 t/s | 0.41s / 70.7 t/s | 0.45s / 100.1 t/s |
| `128K DFlash 2` (`--lora-root`, auto) | `trial-14` (`gen=2`, 0 routed) | то же | 67.6 t/s | 54.4 t/s | 991 / 78.4 t/s | 0.37s / 88.3 t/s | 0.33s / 109.6 t/s |
| `128K DFlash 2` (`--lora-root`, auto) | `OpenUncensored` (`gen=1`) | то же | 74.8 t/s | 65.1 t/s | 1 058 / 84.8 t/s | 0.34s / 89.2 t/s | 0.35s / 120.8 t/s |
| **`128K MTP` (`--lora-root`, auto)** | `base` (none) | **4.6G VRAM, 12.4G RAM (0 на SSD)** | 76.5 t/s | 81.0 t/s | 1 065 / 83.7 t/s | 0.35s / 86.5 t/s | 0.44s / 104.5 t/s |
| **`128K MTP` (`--lora-root`, auto)** | `trial-14` (`gen=2`, 0 routed) | то же | 82.3 t/s | 72.5 t/s | 1 106 / 81.5 t/s | 0.36s / 90.2 t/s | 0.32s / 114.0 t/s |
| **`128K MTP` (`--lora-root`, auto)** | `OpenUncensored` (`gen=1`) | то же | **86.6 t/s** | **73.8 t/s** | **1 082 / 82.4 t/s** | **0.36s / 91.5 t/s** | **0.40s / 113.5 t/s** |
| `128K DFlash 2` (`--expert-cache 1400 --adapt-swaps 0`) | `OpenUncensored` (`gen=1`) | hit rate **9.6-13.8%** (вместо 58-69%) | 48.8 t/s | 45.9 t/s | 1 019 / 56.2 t/s | 0.38s / 70.3 t/s | 0.48s / 83.5 t/s |
| `256K DFlash 2` (`--lora-root`, auto) | `OpenUncensored` (`gen=1`) | 4.1G VRAM, 10.1G RAM (1 296 exp / 2.1G SSD) | 30.9 t/s | 39.5 t/s | 687 / 61.2 t/s | 0.53s / 65.9 t/s | 0.50s / 81.1 t/s |
| `256K MTP` (`--lora-root`, auto) | `OpenUncensored` (`gen=1`) | 4.5G VRAM, 10.8G RAM (905 exp / 1.5G SSD) | 38.5 t/s | 49.7 t/s | 782 / 57.7 t/s | 0.51s / 69.5 t/s | 0.53s / 83.0 t/s |
| `256K MTP` (`--lora-root`, auto) | `nchapman` (`gen=2`) | то же | 60.8 t/s | 56.2 t/s | 783 / 59.0 t/s | 0.46s / 71.5 t/s | 0.51s / 88.5 t/s |
| `256K MTP` (`--lora-root`, auto) | `base` (прогретый кэш) | то же | 74.1 t/s | 56.2 t/s | 853 / 56.9 t/s | 0.52s / 62.7 t/s | 0.52s / 76.9 t/s |

*Примечание по прогреву:* в сериях с тремя адаптерами подряд первый адаптер стартует на холодном VRAM-кэше экспертов (hit rate ~58-62%), а следующие выигрывают от уже прогретого кэша (~66-70%). На `256K MTP`, где `OpenUncensored` шел первым, а `base` третьим, видно, что после прогрева короткие запросы `base` и `nchapman` идут на 56-74 tok/s, а на 32.5K все три варианта выравниваются около 57-88 tok/s.

---

## Разница между 128K и 256K на OpenUncensored (MTP, WSL2)

| Метрика | 128K MTP (`--lora-root`) | 256K MTP (`--lora-root`) | Разница (256K к 128K) |
|---|---:|---:|---:|
| Экспертов на SSD | **0** (все в VRAM+RAM) | **905** (`1.5 GiB` на SSD) | Главная причина падения скорости в WSL2 |
| Холодный prefill 32.5K | **1 082 tok/s** (`30.1 с`) | **782 tok/s** (`41.6 с`) | **-28%** (на 11.5 с дольше) |
| Decode 32.5K T1 (холодный) | **82.4 tok/s** | **57.7 tok/s** | **-30%** |
| Decode 32.5K T2 (тёплый) | **91.5 tok/s** (`TTFT 0.36 с`) | **69.5 tok/s** (`TTFT 0.51 с`) | **-24%** (`TTFT +0.15 с`) |
| Decode 32.5K T3 (тёплый) | **113.5 tok/s** (`TTFT 0.40 с`) | **83.0 tok/s** (`TTFT 0.53 с`) | **-27%** (`TTFT +0.13 с`) |
| Короткий Go / RU (холодный -> прогретый) | **86.6 / 73.8 tok/s** | **38.5-60.8 / 49.7-56.2 tok/s** | **-30% .. -55%** |

**Почему 256K проседает именно в WSL2:** лимит гостевой RAM WSL2 (~23 GiB) минус 5 GiB защитного резерва и `736 MiB` резерва под LoRA (`Bank::host_headroom()`) оставляет на 256K только `10.8 GiB` под RAM-экспертов вместо `12.4 GiB` на 128K (разницу съедают чекпоинты `--prompt-cache 6` и структуры KV-кэша под 256K). Из-за этого 905 экспертов вылетают на SSD. При нативной сборке под Windows (где видны все 48 GiB RAM и работает `--ple-io ram`) этого провала на 256K не будет.

---

## Разбор технических нюансов

1. **Почему `MTP` лучше `DFlash 2` в WSL2 с LoRA:** веса DFlash 2 занимают дополнительно ~300 MiB памяти, что на 128K выталкивает `309` экспертов на SSD (против `0` у MTP) и на 256K усиливает вытеснение до `1 296` экспертов. Кроме того, в `dflash2.hpp` функция `begin_lora_request()` очищает контекстный словарь `vocab_map_` на каждом запросе. По совокупности `MTP --spec 4` даёт более ровный decode и ноль обращений к SSD на 128K.
2. **Влияние `--adapt-swaps 0`:** контрольный прогон с `--expert-cache 1400 --adapt-swaps 0` (максимум на 128K равен 1438; флаг `--expert-cache 1500` на 128K завершается ошибкой старта) снизил hit rate с `58-69%` до `9.6-13.8%` и уронил decode с `74.8-120.8` до `45.9-83.5 tok/s`.
3. **Численный дрейф warm vs cold (почему не нужно требовать 128/128 битового совпадения):** в апстриме Basalt предусмотрен штатный тест `tests/program/prompt_cache_resume_drift_test.py`, допускающий `mean_first_lp_diff <= 0.35` между полным пересчетом префикса с позиции 0 и продолжением из NVFP4-кэша **даже на базовой модели без LoRA** (разные ядра батчевого prefill и пошагового decode/resume). В `a8128f7` изоляция кэша по `generation` (база vs адаптер vs перезагрузка адаптера) работает корректно.
4. **Ограничения форка на будущее (если дорабатывать движок):**
   - Нативная сборка под Windows вернёт доступ к 48 GiB RAM и `--ple-io ram`, убрав SSD-overflow на 256K.
   - В `src/models/qwen4exp/kernels/routed_lora.cu` routed-факторы хранятся в FP32 в pinned mapped RAM (`cudaHostAllocMapped`) с лимитом `kRoutedBytes = 160 MiB` (`nchapman` уже занимает `155.0 MiB`), а матрица `B` читается со страйдом `b[j * rank + r]`. Для `r=2` это почти незаметно, но для routed-адаптеров с `r >= 4` потребуется переход на BF16/FP16 и транспонирование `B`.

---

## Как запускать анцензурный адаптер (готовый рецепт)

Через лаунчер [configs/launchers/qwen4-basalt-lora.sh](../../configs/launchers/qwen4-basalt-lora.sh) в WSL2 (он сам ждет полной загрузки весов и регистрирует адаптер):

```bash
# Рекомендуемый быстрый режим: 128K + MTP (0 экспертов на SSD, 74-114 tok/s)
./configs/launchers/qwen4-basalt-lora.sh --context 128k --adapter OpenUncensored

# Длинный контекст 256K (если 128K не хватает; -25..30% скорости в WSL2)
./configs/launchers/qwen4-basalt-lora.sh --context 256k --adapter OpenUncensored
```

Или вручную:

```bash
LD_LIBRARY_PATH="$HOME/.local/share/basalt-qwen4-lora-test/cuda/lib:$LD_LIBRARY_PATH" \
  "$HOME/.local/share/basalt-qwen4-lora-test/basalt-v2-prefix-cache-preview/bin/basalt" serve \
  /mnt/g/models/Qwen4-35B-A3B-Basalt/Qwen4-35B-A3B-NVFP4.basalt \
  --alias qwen4-35b-a3b-nvfp4 --host 127.0.0.1 --port 8080 \
  --max-running 1 --max-context 131072 \
  --kv nvfp4 --kv-resident 20480 --ple-io direct --pool-workers 4 \
  --drafter mtp --spec 4 --prompt-cache 6 \
  --lora-root "$HOME/.local/share/basalt-qwen4-lora-test/routed-adapters"
```

После строки `[server] weights  loaded` в другом терминале:

```bash
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
curl -fsS http://127.0.0.1:8080/v1/load_lora_adapter \
  -H 'Content-Type: application/json' \
  -d '{"lora_name":"OpenUncensored"}'
```

В каждом HTTP-запросе `POST /v1/chat/completions` передавать `"lora": "OpenUncensored"` и проверять заголовок ответа `X-LoRA-Generation: 1` (без поля `"lora"` запрос идет в базовую модель).
