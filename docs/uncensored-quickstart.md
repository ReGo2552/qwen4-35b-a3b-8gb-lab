# Памятка: локальный запуск Qwen4-35B-A3B с LoRA и Vision на Windows

Короткая инструкция для стенда RTX 5060 8 ГБ + 48 ГБ RAM. Основной рабочий вариант использует нативный Windows-билд upstream Basalt `55b688b` (порт `8091`), который одновременно поддерживает Vision (PNG) и адаптер `OpenUncensored` на одном сервере.

## 1. Основной режим: upstream Basalt `55b688b` (`daily` без LoRA и `lora` по требованию, порт `8091`)

Профиль по умолчанию [configs/daily/daily.json](../configs/daily/daily.json) запускает чистую базу `qwen4-local` без загрузки адаптеров в VRAM: `256K`, `MTP spec=4` (`verify-window=6`), `kv=nvfp4`, `--ple-io direct`, `vision=dynamic`, `temperature=0.6`, `min-p=0.01`. Холодный старт занимает ~21 с, в системе остаётся ~16,3 ГиБ свободной RAM. По результатам [Теста 17](../tests/17-lora-sampling-ab/REPORT.md) и [Теста 21](../tests/21-f1-vision-rematch/REPORT.md) чистая база точнее `OpenUncensored` в коде и аналитике и не даёт ложных отказов на обычных задачах разработки.

Для ситуаций, когда нужен именно `OpenUncensored`, используется профиль [configs/daily/lora.json](../configs/daily/lora.json) (`qwen4-local` + `qwen4-open` на одном сервере, оба с Vision и `temperature=0.6, min-p=0.01`).

Подключение команд в PowerShell из корня репозитория:

```powershell
. .\configs\launchers\qwen-day.ps1

qwen-day-start       # запуск сервера (daily: чистая база, 1 слот, 256K, Vision)
qwen-day-start multi # запуск сервера для 2-4 параллельных агентов (4 слота, 256K, Vision)
qwen-day-status      # проверка профиля, окна, Vision и списка моделей
qwen-day             # запуск pi на чистой базе (подключается к активному профилю или стартует daily)
qwen-day-start lora  # запуск сервера с OpenUncensored (база + qwen4-open)
qwen-day-lora        # запуск pi на OpenUncensored (автостарт профиля lora)
qwen-day-stop        # остановка сервера и освобождение VRAM/RAM
```

Внутри профиля `lora` переключение между базой и адаптером выполняется в `pi` командой `/day open` или `/day base` без перезапуска сервера (`TTFT ~0,3 с`). Профиль [configs/daily/multi.json](../configs/daily/multi.json) (`max-running=4, prompt-cache=8`, [Тест 22](../tests/22-multi-agent-8gb/REPORT.md)) позволяет подключать к одному серверу сразу несколько терминалов `pi` (`32-47 tok/s` на агента, суммарно до `136 tok/s`, без потери соло-скорости). Если уже активен базовый профиль (`daily`, `multi`, `light` или `text`), перед запуском `qwen-day-lora` остановите сервер командой `qwen-day-stop`. Запасные базовые профили `qwen-day-start light` (`128K`, `prompt-cache=1`) и `qwen-day-start text` (`256K`, `vision=off`) также запускаются после `qwen-day-stop`.

### Прямые HTTP-запросы (`127.0.0.1:8091`)

Endpoint: `http://127.0.0.1:8091/v1/chat/completions`. В `daily` доступна `"model": "qwen4-local"`, в профиле `lora` доступны `"qwen4-local"` и `"qwen4-open"`. Поле `"lora"` из старого форка передавать не нужно.

## 2. Запасной вариант: форк `basalt-qwen4-lora` (порт `8080`, без Vision на LoRA)

Нужен только в одном случае: если требуется горячая загрузка нескольких адаптеров (`OpenUncensored`, `nchapman`, `trial-14`) по HTTP без перезапуска сервера. Совместная работа LoRA и PNG в форке заблокирована.

```powershell
# Запуск сервера форка (256K, DFlash 2, PLE в RAM, --lora-vram-mib 4, автозагрузка OpenUncensored)
.\configs\launchers\qwen4-basalt-lora.ps1

# Запуск pi с адаптером через расширение basalt-lora.ts
pi --model basalt/qwen4-35b-a3b-nvfp4@OpenUncensored
```

Для прямых HTTP-запросов к `http://127.0.0.1:8080/v1/chat/completions` передаётся `"lora": "OpenUncensored"`. Горячая подгрузка выполняется через `POST /v1/load_lora_adapter` с телом `{"lora_name":"OpenUncensored"}`.

## 3. Расположение файлов на стенде

| Компонент | Путь |
|---|---|
| Upstream Basalt `55b688b` (основной) | `G:\Basalt\basalt-55b688b-windows-x64\bin\basalt.exe` |
| Профили `daily` / `light` / `text` | `configs/daily/*.json` |
| Лаунчер и расширение `pi` | `configs/launchers/qwen-day.ps1`, `configs/pi/qwen-day.ts` |
| Форк `basalt-qwen4-lora` (запасной) | `G:\Basalt\basalt-qwen4-lora-windows-x64\bin\basalt.exe` ([репозиторий](https://github.com/ReGo2552/basalt-qwen4-lora)) |
| Веса NVFP4 и адаптеры | `G:\models\Qwen4-35B-A3B-Basalt\Qwen4-35B-A3B-NVFP4.basalt`, `adapters\` |

## 4. Частые проблемы

- В WSL2 `pi` или `curl` зависают или возвращают `502` на `127.0.0.1`: сбросьте унаследованный прокси командой `unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY`.
- Не запускайте одновременно серверы на `8091` и `8080`: они делят 8 ГБ VRAM. Перед сменой движка остановите активный сервер.
- При пакетном запуске `pi -p` из скриптов закрывайте `stdin` (`< /dev/null` в WSL, `< NUL` в Windows), иначе процесс ждёт EOF.
