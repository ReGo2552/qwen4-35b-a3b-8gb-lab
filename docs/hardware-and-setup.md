# Выбор квантизации, раскладка на SSD и настройка среды

## Почему на 8 ГБ VRAM выбрали Unsloth `UD-IQ4_XS`, а не `.strata` пакеты

Перед установкой мы сравнили три сборки Qwen4-35B-A3B под Strata по официальным замерам из репозитория `Niko1221/Strata` и карточки `strata-engine/Qwen4-35B-A3B-Strata` на картах с 8-12 ГБ видеопамяти (где эксперты частично уходят в RAM):

| Сборка | Размер весов (+ PLE 11.5 ГБ) | Точность к BF16 (top-1 / KL) | Качество на 454 задачах (HumanEval + GSM8K + MMLU-Pro) | Скорость на <24 GB VRAM |
|---|---:|---|---:|---|
| Strata `Compact` (`strata-q4-lite`) | 11.49 ГБ (~2.13 bpw) | 89.29% / KL `0.2131` | 88.3% (думает примерно вдвое длиннее) | ~112 tok/s на RTX 4070 12 GB (11.6 с на ответ) |
| Strata `Balanced` (`strata-q4-lite`) | 22.64 ГБ (~4.85 bpw) | 96.79% / KL `0.0266` | 92.3% | 27-38.6 tok/s на RTX 5070 / 4070 12 GB |
| Unsloth `UD-IQ4_XS` (`strata` + `iq_pack`) | 20.52 ГБ (~4 bit) | 97.05% / KL `0.0207` | 92.5% | 137.5 tok/s на 12 GB; 90-106 tok/s на RTX 5060 8 GB |

Пакет `Balanced` рассчитан на 24 ГБ VRAM: когда эксперты не помещаются на карту целиком, его бинарник `strata-q4-lite` резко теряет скорость. `Compact` (2.13 бита) теряет точность на коде и логике. Поэтому для 8-12 ГБ карт оптимальным вариантом оказалась GGUF-ветка Strata (`UD-IQ4_XS`).

## Раскладка на NVMe SSD

До перехода модель (32 ГБ в двух GGUF-файлах) лежала на SATA HDD. В `llama.cpp` приходилось отключать `mmap` (`--load-mode none --lazy-mode off`), и загрузка занимала около 3.5 минут.

Для Strata быстрый NVMe SSD нужен под саму модель, подготовленные артефакты (`trunk40.gguf`, `iq_pack`, `mtp-rt`) и `conversation-spill` кэш диалогов. Чтобы не забивать системный диск `C:\`, всё размещено на отдельном NVMe (`G:\`):

```text
G:\
├── models\
│   └── Qwen4-35B-A3B-UD-IQ4_XS\
│       ├── Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf   (20.52 GB)
│       └── Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf   (11.52 GB, PLE n-gram)
└── Strata\                                                (STRATA_DATA_DIR)
    ├── terminal\current\bin\strata.cmd
    ├── models\qwen4-35b-a3b\prepared\UD-IQ4_XS\          (trunk40, mtp-rt, expert-profile)
    └── packs\qwen4-35b-a3b-ud-iq4_xs\                    (iq_pack, tokenizer)
```

Суммарный объём на NVMe: около 55-57 ГБ (32 ГБ GGUF, ~21 ГБ `trunk40` + `iq_pack`, ~2 ГБ терминал Strata, CUDA 13 движок и `mtp-rt`).

## Установка Strata (Windows PowerShell)

Можно запустить скрипт [configs/launchers/setup-strata-ssd.ps1](../configs/launchers/setup-strata-ssd.ps1) или выполнить команды вручную:

```powershell
# 1. Задать папку данных Strata на NVMe SSD
$env:STRATA_DATA_DIR = "G:\Strata"
[Environment]::SetEnvironmentVariable("STRATA_DATA_DIR", "G:\Strata", "User")

# 2. Установить Strata Terminal (~61 МБ)
irm -TimeoutSec 120 https://github.com/Niko1221/Strata/releases/latest/download/install.ps1 | iex

# 3. Первый запуск: скачает CUDA 13 движок (~663 МБ) и MTP-драфтер (~1.7 ГБ),
#    соберёт trunk40 и iq_pack локально из ваших GGUF
.\configs\launchers\qwen4-strata-agent.ps1 -Tui
```

В Strata `0.2.29` флаг `--mtp on` нужно передавать явно, иначе движок не скачает MTP-драфтер при первом старте. В обоих лаунчерах в `configs/launchers/` этот флаг уже включён.

## Настройка агентской среды `pi` на 128K

Strata умеет сама дописать конфигурацию для `pi`:

```powershell
strata connect pi --write --url http://127.0.0.1:8080 --model qwen4-35b-a3b-ud-iq4_xs --context 128k
```

Второй вариант: добавить блок `"strata"` из [configs/pi/models.example.json](../configs/pi/models.example.json) в `~/.pi/agent/models.json`.

Обратите внимание на порог компакции в `~/.pi/agent/settings.json`. Команда `strata connect pi --write` выставляет `"reserveTokens": 64644`, поэтому `pi` начнёт сжимать историю уже около 66K токенов. Чтобы использовать почти всё окно 128K (в нашем тесте диалог доходил до 124.3K), укажите `reserveTokens` на уровне 6144-16384 (пример в [configs/pi/settings.example.json](../configs/pi/settings.example.json)).

## Мониторинг во время работы агента

В Windows Terminal удобно открыть три вкладки:

1. Сервер Strata со встроенным живым монитором:
   ```powershell
   .\configs\launchers\qwen4-strata-agent.ps1 -Tui
   ```
2. Агент `pi` в рабочей папке проекта:
   ```powershell
   pi --model strata/qwen4-35b-a3b-ud-iq4_xs
   ```
3. Потоковый лог движка с точными метриками каждого хода:
   ```powershell
   Get-Content "$env:LOCALAPPDATA\Strata\launch\qwen4-agent.engine.log" -Wait -Tail 30
   ```

Строки вида `prompt 124307 tokens = 124246 reused + 61 read in 461 ms (132.3 tok/s), 645 generated in 7644 ms (84.4 tok/s), drafts accepted 397 of 534` показывают фактический размер контекста, долю попаданий в conversation cache и скорость генерации на каждом шаге.
