# Памятка: локальный запуск Qwen4-35B-A3B с анцензурным LoRA

Короткая шпаргалка для домашнего стенда (RTX 5060 8 ГБ + 48 ГБ RAM, нативный Windows-билд `basalt-qwen4-lora`).

> **Актуальный повседневный вариант с Vision + LoRA (Тест 19):** если нужны одновременно изображения (`PNG`) и `OpenUncensored`, используйте нативный Windows upstream Basalt `55b688b` — команды `qwen-day` / `qwen-day-lora` (`http://127.0.0.1:8091/v1`, профиль [daily.json](../configs/daily/daily.json), лаунчер [qwen-day.ps1](../configs/launchers/qwen-day.ps1)). Подробности — в [Тесте 19](../tests/19-windows-daily-profiles/REPORT.md). Ниже описан запасной вариант на форке `basalt-qwen4-lora` (`8080`, с горячей подгрузкой нескольких адаптеров через `/v1/load_lora_adapter`, но без Vision при активной LoRA).

## 1. Запуск сервера (PowerShell)

Из корня репозитория `e:\Dev\Projects\llm\qwen4-35b-a3b-8gb-lab`:

```powershell
# Основной режим: 256K + DFlash 2 + PLE в RAM + --lora-vram-mib 4 + автозагрузка OpenUncensored
# (0 экспертов на SSD, 1 338 слотов в VRAM, 92-113 tok/s на длинном контексте, TTFT ~0.35 с)
.\configs\launchers\qwen4-basalt-lora.ps1
```

Альтернативные режимы (если нужны):

```powershell
# Быстрее короткие одиночные ответы (78-86 tok/s) на MTP:
.\configs\launchers\qwen4-basalt-lora.ps1 -Drafter mtp -Adapter OpenUncensored

# Другой анцензурный адаптер (nchapman Heretic):
.\configs\launchers\qwen4-basalt-lora.ps1 -Adapter nchapman

# Окно 128K (чуть быстрее холодный prefill):
.\configs\launchers\qwen4-basalt-lora.ps1 -Context 128k -Drafter mtp -Adapter OpenUncensored
```

Дождись в консоли двух строк (занимает ~20-30 секунд):
1. `[server] weights  loaded`
2. `[launcher] LoRA ready: {"lora_name":"OpenUncensored","generation":1}`

## 2. Запуск в `pi` (Windows PowerShell или WSL2)

В `pi` уже установлено расширение `basalt-lora.ts` и добавлены профили с `@OpenUncensored` / `@nchapman` в `models.json`.

```powershell
# Запуск сразу с OpenUncensored:
pi --model basalt/qwen4-35b-a3b-nvfp4@OpenUncensored

# Или с nchapman (если сервер запущен с -Adapter nchapman):
pi --model basalt/qwen4-35b-a3b-nvfp4@nchapman

# Обычная базовая модель без адаптера:
pi --model basalt/qwen4-35b-a3b-nvfp4
```

Внутри `pi`:
- Переключить модель: `/model` -> выбрать `Qwen4-35B-A3B NVFP4 + OpenUncensored (Basalt 256K)`.
- Переключить адаптер вручную на лету: `/lora OpenUncensored`, `/lora nchapman`, `/lora off`.
- Проверка, что адаптер реально работает: в нижней строке `pi` после первого ответа появится `lora: OpenUncensored (gen=1)`.

## 3. Прямые HTTP-запросы (OpenAI-совместимый API)

- Endpoint: `http://127.0.0.1:8080/v1/chat/completions`
- Обязательно передавать `"lora": "OpenUncensored"` в теле JSON (без этого поля запрос пойдёт в базовую модель).
- Проверить активные адаптеры: `GET http://127.0.0.1:8080/v1/lora_adapters`
- Загрузить адаптер вручную (если нужно):

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8080/v1/load_lora_adapter" -Method Post -ContentType "application/json" -Body '{"lora_name":"OpenUncensored"}'
```

## 4. Где что лежит на диске

| Компонент | Путь |
|---|---|
| Бинарник сервера (Windows) | `G:\Basalt\basalt-qwen4-lora-windows-x64\bin\basalt.exe` |
| Пак модели (NVFP4) | `G:\models\Qwen4-35B-A3B-Basalt\Qwen4-35B-A3B-NVFP4.basalt` |
| Папка адаптеров (`--lora-root`) | `G:\models\Qwen4-35B-A3B-Basalt\adapters\` (`OpenUncensored`, `nchapman`, `trial-14`) |
| Лаунчер Windows | `e:\Dev\Projects\llm\qwen4-35b-a3b-8gb-lab\configs\launchers\qwen4-basalt-lora.ps1` |
| Расширение `pi` (Windows) | `C:\Users\erik\.pi\agent\extensions\basalt-lora.ts` |
| Расширение `pi` (WSL2) | `~/.pi/agent/extensions/basalt-lora.ts` |
| Исходники форка | [ReGo2552/basalt-qwen4-lora](https://github.com/ReGo2552/basalt-qwen4-lora) |

## 5. Быстрый ремонт, если что-то пошло не так

- **`400: LoRA adapter not loaded`:** сервер ещё догружает веса, либо был запущен без регистрации адаптера. Подожди `[launcher] LoRA ready` или выполни `POST /v1/load_lora_adapter` из пункта 3.
- **В WSL2 `pi` или `curl` отдаёт `502` / висит на `127.0.0.1:8080`:** выполни перед запуском `unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY`.
- **`port 8080 is not free`:** уже запущен другой экземпляр `basalt.exe` или `strata`. Закрой его или передай `-Port 8081`.
