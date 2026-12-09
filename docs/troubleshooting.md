# Проблемы при настройке и их решения

Ниже перечислены реальные ошибки, которые возникли во время установки, бенчмарков и работы в `pi` на Windows 11.

## 1. `strata models import --plan` не распознаёт `UD-IQ4_XS`

При проверке локальной папки командой `strata models import G:\models\Qwen4-35B-A3B-UD-IQ4_XS --plan` Strata `0.2.29` (Terminal `0.1.78`) вернула `this is not a model size Strata knows`. Команда `models import` не принимает `--family` и `--model` и опирается на автоопределение, где ещё нет сигнатуры `UD-IQ4_XS` для `qwen4exp`.

Обход: передавать семейство и квантизацию явно в `strata launch`:

```powershell
strata launch --family qwen4-35b-a3b --model ud-iq4_xs --model-path "G:\models\Qwen4-35B-A3B-UD-IQ4_XS" --data-dir "G:\Strata" ...
```

В таком виде Strata подхватывает локальные GGUF-файлы и не скачивает 32 ГБ заново.

## 2. `--prefill-head-alias` останавливает запуск движка (exit code 2)

Добавление `--set prefill-head-alias=on` привело к падению `strata.exe` на старте с сообщением `strata generate: --prefill-head-alias is unavailable: it needs --short-read 0`. Мы убрали этот флаг: на контексте 128K Strata и так включает `--kv-resident`, оставляя 950-1105 слотов VRAM под экспертов.

## 3. Низкая скорость (~74 tok/s) при 14 ГБ свободной RAM

При дефолтном резерве `--ram-keep-gib 8.00` на 48 ГБ ОЗУ Strata не помещала 10.7 GiB PLE-таблицу в оперативную память рядом с 16.25 GiB ареной экспертов и читала PLE напрямую с SSD. Снижение порога флагом `--set STRATA_RAM_KEEP_GIB=4` включило `--ple-io ram` и подняло скорость до 93.5-106.2 tok/s при 6-7 ГБ свободной RAM.

## 4. MTP-драфтер не загружается сам

По правилам Strata `0.2.29` обычный запуск модели не скачивает драфтер без явного запроса. Чтобы загрузить ~1.7 ГБ весов и собрать `mtp-rt` (~928 MiB VRAM), при первом старте нужно указать `--mtp on`.

## 5. `pi` выдаёт `Model "strata/qwen4-35b-a3b-ud-iq4_xs" not found`

В отличие от `llama-server.exe` с ручным `--alias qwen4-35b-a3b`, Strata публикует в `/v1/models` идентификатор `qwen4-35b-a3b-ud-iq4_xs`. Нужно выполнить `strata connect pi --write --url http://127.0.0.1:8080 --model qwen4-35b-a3b-ud-iq4_xs --context 128k` или прописать провайдер `strata` в `~/.pi/agent/models.json` по образцу [configs/pi/models.example.json](../configs/pi/models.example.json).

## 6. Слишком ранняя компакция в `pi` на 128K

Команда `strata connect pi --write` записывает в `~/.pi/agent/settings.json` значение `"reserveTokens": 64644`, из-за чего `pi` сжимает диалог примерно на 66K токенов. Если нужно вести сессию до 115K-124K, уменьшите `reserveTokens` до `6144` или `16384`.

## 7. Особенности Windows PowerShell 5.1 в скриптах автоматизации

- `Set-Content -Encoding UTF8` в PowerShell 5.1 добавляет UTF-8 BOM, из-за которого `go build` падает на `go.mod` (`errors parsing go.mod`). Для генерации файлов Go используйте `[System.IO.File]::WriteAllText($path, $text, (New-Object System.Text.UTF8Encoding($false)))`.
- Перед загрузкой скриптов через `irm` явно включайте TLS 1.2: `[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12`.
- В скриптах `.ps1` без BOM избегайте кириллицы в строковых литералах, иначе PowerShell 5.1 прочитает файл в Windows-1251.
