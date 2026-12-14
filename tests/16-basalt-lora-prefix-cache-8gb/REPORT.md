# Тест 16. Basalt runtime LoRA + prefix cache: WSL2 (23 GiB) против нативного Windows (48 GiB), 128K vs 256K

Замер форка [basalt-qwen4-lora](https://github.com/ReGo2552/basalt-qwen4-lora) (`main`, коммиты `a8128f7` в WSL2 и оптимизированная нативная Windows-сборка `91473ce` с `--lora-vram-mib 4`, коалесцированной раскладкой routed LoRA `B` и сохранением живого состояния `DFlash 2`) на RTX 5060 8 ГБ + 48 ГБ RAM.

Сырые данные: [WSL2 JSON](../../data/bench-basalt-lora-prefix-cache.json) | [Windows JSON](../../data/bench-basalt-lora-windows.json) | Скрипт: [bench.py](bench.py) | Лаунчеры: [Windows PowerShell](../../configs/launchers/qwen4-basalt-lora.ps1) / [WSL2 Bash](../../configs/launchers/qwen4-basalt-lora.sh)

---

## Короткий итог

1. **Нативная сборка под Windows (`91473ce`, 48 ГБ RAM + `--ple-io ram`) полностью сняла просадку 256K:** все эксперты и вся 10.7 GiB таблица PLE поместились в ОЗУ (**0 экспертов на SSD**), загрузка пака ускорилась с 46 с до **17-21 с**, загрузка адаптера занимает **0.21 с**.
2. **Главный профиль для анцензурного адаптера на Windows: `256K + DFlash 2 + --lora-vram-mib 4 + --ple-io ram`.** На `OpenUncensored` он держит **1 338 слотов экспертов в 8 ГБ VRAM**, выдаёт **2 070 tok/s** холодного prefill (в **3.0x быстрее** WSL2 `687 tok/s`), **92.5 tok/s** decode на холодном 32.5K и **104.6-112.6 tok/s** на тёплых ходах с **TTFT 0.35-0.36 с** (на уровне базового Basalt без `--lora-root`).
3. **Эффект `--lora-vram-mib 4` против дефолтных `105 MiB` (чистый A/B на Windows 256K DFlash 2):** освобождает **+197 слотов экспертов в VRAM** (`1 338` против `1 141`), поднимает hit rate с `55.2-63.4%` до `59.3-70.0%` и ускоряет decode `OpenUncensored` на **+6..12.5%** (`92.5 / 104.6 / 112.6` против `82.2 / 96.1 / 106.3 tok/s`).
4. **Разница `128K` vs `256K` на нативном Windows почти исчезла:** на обоих окнах `0` экспертов на SSD, короткий decode одинаковый (`81.2 / 78.4` против `81.7 / 74.7 tok/s` на MTP), на длинном 32.5K `256K DFlash 2` даже быстрее `128K MTP` (`92.5-112.6` против `81.6-109.4 tok/s`). Единственный плюс 128K на Windows: холодный prefill 32.5K быстрее примерно на 25% (`2 854` против `2 149 tok/s`).
5. **Если запускать в WSL2 (~23 GiB RAM):** там остаётся оптимальным `128K + --drafter mtp --spec 4` (`0` экспертов на SSD, `74-114 tok/s`), а `256K` в WSL2 сбрасывает 905-1 296 экспертов на SSD и теряет 25-35%. Не используйте диагностические флаги `--expert-cache 1400/1500 --adapt-swaps 0`: они роняют hit rate с `58-69%` до `9.6-13.8%`.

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

## Нативная сборка под Windows (48 ГБ RAM, `--ple-io ram`, коммит `91473ce`)

Собрано на GitHub Actions `windows-2022` (MSVC 19.44 + CUDA 13.0.2, `sm_120`, workflow `.github/workflows/build-windows-qwen4.yml`) поверх правок:
- `--lora-vram-mib 4` (экономия ~101 MiB VRAM -> +197 слотов экспертов для `OpenUncensored`/`nchapman`);
- транспонированная FP32-раскладка routed LoRA `B` (`[expert, rank, embd]`) для коалесцированных чтений по PCIe и смежного AVX2-цикла на CPU (`routed_lora_parity` на RTX 5060: `max_abs <= 4.2e-8`, rank 7 выполняется за 45 мкс наравне с rank 2);
- сохранение живого состояния `DFlash 2` (`rings` и `vocab_map_`) при непрерывном продолжении того же `generation` (с полным сбросом при смене адаптера, откате или восстановлении из кэша).

Единые параметры на Windows: `--max-running 1 --kv nvfp4 --kv-resident 20480 --ple-io ram --ram-reserve-mib 3072 --pool-workers 4 --prompt-cache 6`, `0` экспертов на SSD и `10.7 GiB` PLE целиком в RAM во всех 5 профилях:

| Профиль (Windows 48 ГБ RAM) | Адаптер | Слотов в VRAM (hit) | Short Go | Short RU | 32.5K T1 cold (prefill / dec) | 32.5K T2 warm (TTFT / dec) | 32.5K T3 warm (TTFT / dec) |
|---|---|---|---:|---:|---:|---:|---:|
| `256K DFlash 2` (без `--lora-root`) | `base` | 1 317 (58.5-65.8%) | 73.0 t/s | 70.3 t/s | 3 460 / 85.4 t/s | 0.41s / 96.4 t/s | 0.38s / 125.0 t/s |
| **`256K DFlash 2` (`--lora-vram-mib 4`)** | **`OpenUncensored`** | **1 338 (59.3-70.0%)** | **72.8 t/s** | **69.4 t/s** | **2 070 / 92.5 t/s** | **0.35s / 104.6 t/s** | **0.36s / 112.6 t/s** |
| `256K DFlash 2` (`--lora-vram-mib 4`) | `base` | 1 338 (59.9-68.9%) | 85.0 t/s | 70.2 t/s | 3 572 / 92.1 t/s | 0.36s / 97.5 t/s | 1.33s* / 121.2 t/s |
| `256K DFlash 2` (`--lora-vram-mib 105`) | `OpenUncensored` | 1 141 (55.2-63.4%) | 67.6 t/s | 66.9 t/s | 2 210 / 82.2 t/s | 0.38s / 96.1 t/s | 0.41s / 106.3 t/s |
| **`256K MTP` (`--lora-vram-mib 4`)** | **`OpenUncensored`** | **1 307 (59.6-67.5%)** | **81.2 t/s** | **78.4 t/s** | **2 149 / 77.5 t/s** | **0.46s / 76.8 t/s** | **0.44s / 105.7 t/s** |
| `256K MTP` (`--lora-vram-mib 4`) | `nchapman` | 1 307 (59.4-68.1%) | 86.0 t/s | 70.9 t/s | 2 157 / 80.5 t/s | 0.42s / 86.7 t/s | 0.42s / 101.3 t/s |
| `256K MTP` (`--lora-vram-mib 4`) | `base` | 1 307 (60.8-67.3%) | 80.1 t/s | 74.5 t/s | 3 801 / 78.7 t/s | 0.41s / 87.1 t/s | 0.41s / 96.5 t/s |
| `128K MTP` (`--lora-vram-mib 4`) | `OpenUncensored` | 1 385 (60.2-66.8%) | 81.7 t/s | 74.7 t/s | 2 854 / 81.6 t/s | 0.41s / 89.4 t/s | 0.47s / 109.4 t/s |
| `128K MTP` (`--lora-vram-mib 4`) | `base` | 1 385 (60.1-68.9%) | 84.7 t/s | 78.3 t/s | 5 056 / 91.3 t/s | 0.38s / 92.2 t/s | 0.42s / 108.4 t/s |

*Примечание:* на Windows-версии с 48 ГБ RAM расстановка драфтеров перевернулась по сравнению с WSL2. Когда экспертам и PLE хватает ОЗУ (0 на SSD), **`DFlash 2` с сохранением live-состояния заметно обходит `MTP` на длинных диалогах** (`92.5 / 104.6 / 112.6` против `77.5 / 76.8 / 105.7 tok/s` на 256K), а `MTP` остаётся быстрее на коротких одиночных вопросах (`81.2 / 78.4` против `72.8 / 69.4 tok/s`).

---

## Сводная таблица замеров в WSL2 (~23 GiB RAM, коммит `a8128f7`)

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

### Вариант 1 (рекомендуемый): нативный Windows (48 ГБ RAM, 256K, 0 на SSD, 92-113 tok/s)

Через PowerShell-лаунчер [configs/launchers/qwen4-basalt-lora.ps1](../../configs/launchers/qwen4-basalt-lora.ps1) (сам запускает `G:\Basalt\basalt-qwen4-lora-windows-x64\bin\basalt.exe` с `--ple-io ram --lora-vram-mib 4` и автоматически регистрирует адаптер):

```powershell
# Основной режим: 256K + DFlash 2 + OpenUncensored (92-113 tok/s на длинном контексте)
.\configs\launchers\qwen4-basalt-lora.ps1

# Если важнее короткие ответы (78-86 tok/s) или адаптер nchapman:
.\configs\launchers\qwen4-basalt-lora.ps1 -Drafter mtp -Adapter OpenUncensored
.\configs\launchers\qwen4-basalt-lora.ps1 -Drafter mtp -Adapter nchapman
```

### Вариант 2: WSL2 (если работаешь целиком внутри Ubuntu)

Через лаунчер [configs/launchers/qwen4-basalt-lora.sh](../../configs/launchers/qwen4-basalt-lora.sh) (в WSL2 на 23 GiB RAM держи `128k` + `mtp`):

```bash
./configs/launchers/qwen4-basalt-lora.sh --context 128k --adapter OpenUncensored
```

В каждом HTTP-запросе `POST /v1/chat/completions` передавать `"lora": "OpenUncensored"` и проверять заголовок ответа `X-LoRA-Generation: 1` (без поля `"lora"` запрос идет в базовую модель).
