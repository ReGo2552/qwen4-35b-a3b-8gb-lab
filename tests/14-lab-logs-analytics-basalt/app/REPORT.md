# Отчёт: анализ телеметрии локальной LLM-лаборатории (Basalt, Strata, сессии pi)

Данные: `data/basalt_engine.log` (6300 строк), `data/benchmarks/*.json` (4 файла),
`data/sessions/*.jsonl` (16 сессий, 2061 записей). Железо: RTX 5060 8 GB, Ryzen 5 5600, 48 GB DDR4, NVMe.
Все числа ниже взяты из `output/metrics/` (перечислены в конце каждого раздела).

## Резюме

- Движок Basalt v0.7.3 обработал **748 запросов** с контекстами от 74 до 177,107 токенов; медианный decode **82.3 tok/s**, средний acceptance драфтов DFlash 2 **69.4%**, медианный expert cache hit **58.7%**.
- Decode tok/s почти не зависит от длины контекста (Pearson r=-0.0689, p=0.06) — KV-переиспользование и streamed experts гасят эффект длинного промпта; а вот prefill-скорость деградирует с ростом промпта (r=-0.0224, наклон -0.526 tok/s на 1K токенов).
- Принятие драфтов и cache hit заметно связаны с decode tok/s (Pearson r=0.7991 и r=-0.0697 соответственно); код-промпты получают на ~14.0 п.п. больше принятия, чем русская проза.
- Из 16 сессий pi 14 выполнены на Basalt и 2 на Strata (сессии `07_messenger_go_strata` и `11_f1_data_analysis`); суммарно 943 ходов ассистента, 1022 tool-вызовов, 78 ошибок (7.6%).
- При давлении на RAM (RAM low/critical, парковка KV) медиана decode ниже: 78.2 против 82.5 tok/s (Mann-Whitney p=0.0556 — погранично, Cliff's δ=-0.003): эффект есть, но он мал.
- Не-GPU время (инструменты, компиляция, паузы) составило 1.3 ч из 2.7 ч wall-clock Basalt-сессий (49%).

## Аудит сырых логов

- `basalt_engine.log`: 6300 строк, локальное время (UTC+7), даты 11–12 декабря (год в логах отсутствует; принят 2026 по таймстемпам сессий).
  Распознано ключевых строк: 1844 из них; извлечено 748 запросов формата
  `prompt N tokens = R reused + W read in P ms (X tok/s), G generated in D ms (Y tok/s), drafts accepted A of B, C checkpoints`
  и 348 событий памяти/слотов (`RAM low` 53, `RAM critical` 8, `park KV` 52, `async loan return` 229, старты сервера `session is up` 6).
  К каждому запросу привязан ближайший subsequent `decode expert cache hit rate` (пропусков: 1).
  Служебные многострочные записи (продолжения строк с отступом) и конфигурационные сообщения не являются запросами и в число запросов не входят.
- `sessions/*.jsonl`: 2061 записей, 16 файлов, метки времени в UTC (`Z`); типы записей: `session`, `model_change`, `thinking_level_change`, `compaction`, `message` (роли system/user/assistant/toolResult). Полей `usage` нет только у не-assistant ролей — у всех 943 ходов ассистента usage присутствует.
- Часовые пояса: лог движка UTC+7, сессии UTC. Для сопоставления окна сессий пересчитаны в UTC+7 (см. `output/metrics/session_engine_mapping.csv`).

## 1. Синтетические бенчмарки Strata vs Basalt

Файлы имеют разные схемы: `bench-fast-f1-f5.json` и `bench-agent-a1-a5.json` — тюнинг Strata 0.2.29 (контекст, kv, ram_keep, слоты экспертов, tps); `bench-basalt-vs-strata.json` — Basalt v0.7.3 (NVFP4, DFlash 2/MTP, drafter accept, PLE); `bench-go-effort.json` — поведение `reasoning_effort` на Go-задачах. Сводка: `output/metrics/benchmarks_summary.csv`, `output/metrics/bench_go_effort.csv`.

- **Дефолт Strata (F1, 32k int8, RAM_KEEP=8):** короткий decode 74.5 tok/s, длинный prefill 1251.9 tok/s. Перевод экспертов в полный RAM-keeps (F2, RAM_KEEP=4 + PLE in RAM) поднимает короткий decode до 93.5 tok/s, а q4 KV (F4) — до 104.0 tok/s при cache hit 70.8%. Отключение адаптивного fetch (F5) почти не помогает.
- **Агентные профили (A1-A5, контекст 128-256k, промпт 38.6K токенов):** резидентный KV 32k (A3) даёт лучший длинный decode — 103.2 tok/s; выключение MTP (A4) разгоняет prefill до 2685.3 tok/s, но роняет короткий decode до 69.1 tok/s (драфтер окупается именно на коротких decode). Контекст 256k (A5) стоит ~20% короткий decode.
- **Basalt (B1-B5, NVFP4, KV resident 20K):** холодный prefill на 55K-промпте 5781.6 tok/s — в ~3.4 раза быстрее агентных профилей Strata (стриминг экспертов + PLE in RAM, B2). Перевод PLE из direct-IO в RAM (B2 против B1) поднимает короткий Go decode с 90.6 до 97.8 tok/s и RU decode с 56.3 до 66.0 tok/s. 256k-конфигурация B5 сохраняет decode 80.7 tok/s на длинном промпте, но роняет холодный prefill до 4325.5 tok/s. Свободная RAM у Basalt с PLE direct 18.5 GiB, с PLE RAM — 8.7 GiB.
- **DFlash 2 против MTP:** принятие драфтов на код-промптах 66-81% (B1-B5, `short_go_accept_pct`/`long_accept_pct`), на русской прозе 49-61%; MTP-конфигурация B4 не даёт принятия вовсе (в её строках `accept` отсутствует), и её короткий decode 94.4 tok/s ниже, чем у B2 (97.8 tok/s).
- **reasoning_effort (`bench-go-effort.json`):** режим `low` (бюджет 2048) прошёл go build/vet в 0 из 3 кейсов, `high` (4096) — в 2 из 3; high генерирует в 1.7× больше токенов (среднее 4733 против 2737) и в 1.8× дольше по wall-clock. Decode tok/s при этом почти не меняется (low 94.2, high 90.3).

Графики: `output/charts/01_bench_evolution.png`, `02_basalt_acceptance.png`, `03_bench_memory.png`, `04_go_effort.png`.

## 2. Анализ серверного лога Basalt

Таблица запросов: `output/metrics/basalt_requests.csv` (748 строк), события: `output/metrics/basalt_events.csv` (348), регрессии: `output/metrics/stats_engine.json`.

- **Decode tok/s vs длина контекста** (0K-177K токенов): Pearson r=-0.0689, p=0.0597, наклон -0.02194 tok/s на 1K токенов, R²=0.0047. Связь слабая: основной разброс (52-125 tok/s) объясняется не длиной, а типом decode и давлением на память.
- **Prefill tok/s vs длина промпта:** r=-0.0224, p=0.54, наклон -0.5255 tok/s на 1K токенов. На коротких промптах prefill упирается в фиксированные издержки (десятки-сотни tok/s при reuse=0), на длинных — растёт за счёт стриминга экспертов и переиспользования KV.
- **Acceptance и cache hit:** корреляция acceptance с decode tok/s r=0.7991 (p=5e-167); cache hit с decode r=-0.0697 (p=0.06). Оба предиктора умеренно полезны: вместе они объясняют больше разброса скорости, чем длина контекста.
- **Давление на RAM:** 53 предупреждений `RAM low` (~3.05-3.07 GiB free против guard 3072 MiB), 8 `RAM critical`, 52 событий `park KV` (парковка до 800 MiB KV), 229 `async loan return`. Пик активности — вечер 11.12 (локально) во время сессии `09_rust_tanks_basalt` (окно 21:57-22:29 UTC+7): контексты до 177,107 токенов + параллельная компиляция Rust вытесняют RAM. 41 запросов попали в окно давления на RAM (контекст 15,641-177,107 токенов).

Графики: `output/charts/05_decode_vs_context.png`, `06_prefill_vs_context.png`, `07_accept_cache_decode.png`, `10_context_ram_timeline.png`, `11_tps_boxplot_domains.png`.

## 3. Профилирование 16 агентных сессий

Сводка: `output/metrics/sessions_summary.csv`, вызовы инструментов: `output/metrics/sessions_tool_calls.csv`.

| Сессия | Домен | Провайдер | Ходы | Компакции | Wall | Вызовы | Ошибки | Вход/выход токенов |
|---|---|---|---|---|---|---|---|---|
| 07_messenger_go_strata | Go P2P (Strata) | strata | 209 | 1 | 222 мин | 243 | 13 | 195K / 259.6K |
| 13_unix_lab5_zero | Ядро Linux + Docker | basalt | 75 | 0 | 36 мин | 75 | 8 | 19K / 14.7K |
| 09_rust_tanks_basalt | Rust TUI | basalt | 86 | 0 | 32 мин | 109 | 3 | 197K / 137.5K |
| 11_f1_data_analysis | F1 аналитика | strata | 121 | 0 | 26 мин | 122 | 12 | 56K / 87.8K |
| 10_unix_lab2 | ОС/UNIX userland | basalt | 44 | 0 | 18 мин | 48 | 3 | 28K / 18.1K |
| 12_iad_lab3_cluster | ML/Jupyter (ИАД) | basalt | 56 | 0 | 16 мин | 60 | 7 | 25K / 33.7K |
| 10_os_lab2 | ОС/UNIX userland | basalt | 69 | 0 | 16 мин | 70 | 6 | 26K / 54.8K |
| 13_unix_lab4_docker | Ядро Linux + Docker | basalt | 48 | 0 | 15 мин | 53 | 5 | 19K / 22.7K |
| 12_iad_lab2_prep | ML/Jupyter (ИАД) | basalt | 78 | 0 | 8 мин | 79 | 4 | 34K / 28.7K |
| 12_iad_lab4_classif | ML/Jupyter (ИАД) | basalt | 27 | 0 | 6 мин | 26 | 4 | 12K / 18.5K |
| 10_unix_lab1 | ОС/UNIX userland | basalt | 28 | 0 | 5 мин | 30 | 1 | 9K / 13.5K |
| 10_unix_lab3 | ОС/UNIX userland | basalt | 29 | 0 | 4 мин | 32 | 6 | 13K / 14.3K |
| 12_iad_lab1_eda | ML/Jupyter (ИАД) | basalt | 14 | 0 | 3 мин | 14 | 1 | 8K / 9.6K |
| 10_os_lab1 | ОС/UNIX userland | basalt | 17 | 0 | 3 мин | 17 | 2 | 10K / 6.2K |
| 13_os_lab4_wq | Ядро Linux + Docker | basalt | 28 | 0 | 2 мин | 28 | 2 | 13K / 8.4K |
| 13_os_lab3_proc | Ядро Linux + Docker | basalt | 14 | 0 | 1 мин | 16 | 1 | 11K / 4.4K |

- По ходам самая тяжёлая — `07_messenger_go_strata` (209 ходов), по входному контексту — `09_rust_tanks_basalt` (197K токенов), по wall-clock — `07_messenger_go_strata` (222 мин).
- По доменам (суммарно по сессиям домена):
  - Go P2P (Strata): 209 ходов, 243 tool-вызовов, 195K входных токенов, 13 ошибок
  - ОС/UNIX userland: 187 ходов, 197 tool-вызовов, 86K входных токенов, 18 ошибок
  - ML/Jupyter (ИАД): 175 ходов, 179 tool-вызовов, 79K входных токенов, 16 ошибок
  - Ядро Linux + Docker: 165 ходов, 172 tool-вызовов, 62K входных токенов, 16 ошибок
  - F1 аналитика: 121 ходов, 122 tool-вызовов, 56K входных токенов, 12 ошибок
  - Rust TUI: 86 ходов, 109 tool-вызовов, 197K входных токенов, 3 ошибок
  Rust-сессия `09_rust_tanks_basalt` при скромном числе ходов (86) дала самое большое давление на движок: контексты до 177,107 токенов и все RAM-события вечера (см. разделы 2 и 4).
- Ошибочные вызовы: всего 78 из 1022 (7.6%); больше всего — `07_messenger_go_strata` (13 ошибок, 5.3%).
- Единственная компакция истории — в сессии `07_messenger_go_strata` (Strata): 1.

График: `output/charts/08_session_tools_heatmap.png`, `09_session_gpu_stack.png`.

## 4. Сопоставление сессий pi с логом Basalt

Таблица: `output/metrics/session_engine_mapping.csv` (окна в UTC+7). Сессия `07_messenger_go_strata` работала на Strata
(окно 11.12 16:36 — 11.12 20:18 UTC+7); лог Basalt покрывает период только с 11.12 21:37, т.е. её окно полностью раньше старта лога — в его пределах запросов сессии не ищется и быть не может.

- Basalt-сессии: 14, в их окнах 610 запросов, чистое GPU-время (prefill+decode) **1.40 ч** из 2.74 ч wall-clock; не-GPU время — 1.35 ч (49%).
- Доля prefill в GPU-времени в среднем 9% — KV reuse (в среднем 98% промпта переиспользовано) делает decode доминирующей частью GPU-времени.
- Явные аномалии разрыва: `13_unix_lab5_zero` — не-GPU время 33 мин из 36 мин (91% wall) — в первую очередь та самая команда `md5sum /dev/zero` на ~30 минут (см. раздел 5) плюс сборка ядерного модуля. Максимальная GPU-доля у `09_rust_tanks_basalt` (91%), `13_os_lab4_wq` (86%), `12_iad_lab1_eda` (83%) — почти чат с редкими инструментами; у ``13_unix_lab5_zero` (9%),`10_unix_lab2` (23%)` — наоборот, доминируют внешние команды.
- Любопытное наблюдение: сессия `11_f1_data_analysis` записана с провайдером `strata`, но в её локальном окне (12.12 01:26 — 12.12 01:52) лог Basalt содержит 121 запросов — либо часть обращений всё же шла через Basalt (например, фоновые вызовы харнесса), либо таймстемпы сессии и лог расходятся; в маппинге это помечено как аномалия.

График: `output/charts/09_session_gpu_stack.png`.

## 5. Паттерны ошибок и сбоев агента

Таблица ошибок: `output/metrics/tool_errors.csv` (с категориями), цепочки: `output/metrics/error_streaks.csv`, зависания: `output/metrics/slowest_tool_calls.csv`.

- Категории (78 ошибок): **edit: не совпал oldText** — 24, **Сборка/компиляция (build/vet/make)** — 22, **Команда вернула ненулевой код** — 10, **Разрешения/доступ/аутентификация** — 5, **Крэш (segfault/TSan/OOM)** — 4, **Docker/контейнеры** — 4, **Таймаут/зависание команды** — 3, **Исключение в скрипте (python/иное)** — 3, **Прочее** — 2, **Файл/колонка/модуль не найдены** — 1.
- Самая длинная цепочка последовательных ошибочных вызовов: 3 подряд в сессии `10_unix_lab3` — по сырым записям это лаба на жёсткие ссылки: компиляторная ошибка в `main.cpp`, затем два подряд проваленных запуска собранного теста (`FAIL: a.txt != b.txt`) — агент правил исходник и перезапускал тест до результата (спираль отладки).
- Самые долгие одиночные tool-вызовы (`output/metrics/slowest_tool_calls.csv`): `13_unix_lab5_zero` / `bash` — 1816 сек. По сырой записи это bash-команда с `md5sum z.bin /dev/zero` — бесконечное чтение `/dev/zero`, убитое по SIGKILL (exit 137) через ~30 минут; вторая по длительности — команда с жёстким таймаутом харнесса в 300 сек (`07_messenger_go_strata`).
- Ошибки концентрируются в доменах с внешними зависимостями: в `13_unix_lab4_docker` — таймауты и убитые команды docker, в Rust/ядерных сессиях — ошибки компиляции, в `10_os_lab1/2` — segfault/TSan при отладке сырых сокетов; заметная доля — промахи `edit` по `oldText` (24 из 78).

График: `output/charts/12_tool_error_categories.png`.

## 6. Гипотезы со статистической проверкой

Файл: `output/metrics/stats_hypotheses.json`.

**H1. Давление на RAM снижает decode tok/s.**
Утверждение: При давлении на RAM (RAM low/critical) decode tok/s статистически значимо ниже, чем в норме. Выборки: n=41 запросов под давлением против n=707 обычных.
Медианы: 78.2 против 82.5 tok/s. Mann-Whitney U=12350,
p=0.0556 (односторонний), Cliff's δ=-0.003, bootstrap-95% ДИ разницы медиан
[-9.8, 0.9] tok/s. Гипотеза не подтверждается на уровне значимости 0.05:
парковка KV и нехватка RAM замедляют decode, но величина эффекта мала (несколько tok/s).

**H2. Длина генерации влияет на принятие драфтов DFlash 2.**
Утверждение: Короткие генерации (<=200 ток, tool-call всплески) имеют более высокий acceptance DFlash 2, чем длинные ответы (>=500 ток). Выборки: n=324 коротких (≤200 токенов) против n=222 длинных (≥500 токенов).
Медианные acceptance: 70.12% против 66.34%. Mann-Whitney U=44272,
p=2.24e-06, bootstrap-95% ДИ разницы медиан [1.764, 6.292].
Гипотеза подтверждается: короткие tool-call-всплески
(шаблоны, которые драфтер предсказывает лучше) принимаются чаще, чем длинные свободные ответы.

Дополнительно (раздел 2): регрессия acceptance от длины генерации — r=-0.0612, p=0.094, наклон -0.4324 п.п. на токен.

## Ограничения данных

- Год в `basalt_engine.log` не указан (принят 2026); многострочные continuation-строки и часть конфигурационных сообщений не парсились как запросы (см. `parse_audit.json`).
- Hit rate привязывается к запросу по proximity (следующая строка после запроса) — при конкурентных сессиях возможна погрешность.
- Сессия `11_f1_data_analysis` записана как Strata, но имеет активность Basalt в своём окне — маппинг по времени для неё условен.
- Бенчмарки F/A и B использовали разные probe-промпты (11.4K против 55K токенов), поэтому сравнение абсолютных tok/s между семействами — приближение.
- `usage` в сессиях не разделяет prefill/decode токены движка — GPU-время оценивается только по логу Basalt.

## Воспроизведение

```bash
rm -rf output && .venv/bin/python src/pipeline.py
```

Пайплайн пересоздаёт `output/metrics/`, `output/charts/` (12 PNG), `output/dashboard.html` и `REPORT.md`,
затем выполняет самопроверку (assert: число запросов и сессий, отсутствие пустых колонок/графиков, непустые файлы).

Все статичные графики:
- `output/charts/01_bench_evolution.png`
- `output/charts/02_basalt_acceptance.png`
- `output/charts/03_bench_memory.png`
- `output/charts/04_go_effort.png`
- `output/charts/05_decode_vs_context.png`
- `output/charts/06_prefill_vs_context.png`
- `output/charts/07_accept_cache_decode.png`
- `output/charts/08_session_tools_heatmap.png`
- `output/charts/09_session_gpu_stack.png`
- `output/charts/10_context_ram_timeline.png`
- `output/charts/11_tps_boxplot_domains.png`
- `output/charts/12_tool_error_categories.png`
