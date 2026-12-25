# Что ещё нужно Mirro — состояние на 24.12.2026

## Проверки сегодня
| Проверка | Результат |
|---|---|
| Компиляция (320 файлов) | ok |
| `code_checkup`: shadowed | 0 |
| `code_checkup`: «один return» | 3224 функций, 111 нарушений (baseline, новых нет) |
| `code_checkup`: дубли функций | дублей нет; 6 кандидатов на общий код: `_words`, `answer`, `explain`, `find`, `load`, `run` |
| `tools/dev_backlog.json` | 66 задач: все 66 done (0 todo) |
| Дашборд | `web/mirro-meysto-dashboard.html`, задача `MirroDashboardRefresh` — Ready |
| Бэкапы | `backups/backup_*.mirro.enc` ~225 МБ, последний 24.12 20:18; свободно на D: ~112 ГБ |
| Логи | ротация: `tools/rotate_logs.py` (вызов из `night_status.py`); `calls.jsonl` 10.5 МБ, `mindstream.jsonl.bak` 54.9 МБ |
| Сервер Mirro | ~1.2–1.5 ГБ RAM (Private; рабочий набор ~0.6 ГБ) |

## Что уже работает
- Генерация: `nlg-from-triples`, `provider-generation`, `provider-context`,
  `think-provider`/`think-mode` (qwen3), ReAct-цикл и критик.
- Данные: автодобавление пар (пул → проверка → тесты → push), генератор пар из графа,
  чистка/дедупликация базы и графа, русское покрытие до 60.9%.
- Скиллы: реестр `algos/skills`, перевод единиц, калькулятор и дата/время;
  `code-skill-english` и `code-skill-guard`.
- QA: `self_quiz`, `ru_eval`, чекап кода с задачами, калибровка уверенности,
  качество знаний в ночной сводке.
- Инфраструктура: Java-демон (сервер, пары, планировщик, исполнитель, чекап),
  ночной сторож, дашборд с задачей планировщика.

## Чего не хватает

### P0 — без этого нет автономной разработки
- [x] **Локальная модель вместо внешнего провайдера.** Ollama на
      localhost:11434, модели на **D:\ollama-models** (`OLLAMA_MODELS`),
      провайдер `local` в `scripts/providers.py`.
- [x] 1.5B проверена: короткие ответы — 8.8 с, длинный контекст — пусто/отказ.
- [x] 3B-coder проверена (`tools/model_bench.py`) и включена по умолчанию;
      1.5B остаётся через `MIRRO_LOCAL_MODEL=qwen2.5-coder:1.5b`.
- [x] Режим малой задачи: `MIRRO_LOCAL_CODING=1 python tools/dev_executor.py --small`
      — контекст ~4 КБ, один файл, SEARCH/REPLACE, `git apply --check`, откат.
- [x] **3B-режим рабочий**: локальная `qwen2.5-coder:3b` выполнила 5 задач —
      `units-number-near-unit` (02591db), `units-small-values-format` (15162e8),
      `units-decimal-comma` (cdf7ce1), `units-no-space-number` (d2b863d),
      `units-accusative-forms` (2b3f212).
- [x] Запуск: `Start-Mirro.ps1` (поиск Python, фон, `/health`, не блокирует окно),
      `start_mirro.bat` — тонкая обёртка.

### P1 — качество ответов
- [x] **Генерация**: `nlg-from-triples` и `provider-generation` — Mirro порождает
      ответ из фактов графа/контекста, а не только отдаёт найденный текст.
- [x] **Индекс**: `index-limits` — покрытие индекса расширено на всю базу.
- [x] **Эмбеддинги**: `embedding-coverage` (CBOW) и `embeddings-ollama` (bge-m3).
- [x] Диалог и знания: зонд, честный отказ, follow-up, НДС, столицы, авторы,
      журнал диалогов.

### P2 — надёжность и чистота
- [x] **Калибровка уверенности** по эталонам (`confidence-calibration`).
- [x] **Скиллы**: калькулятор и дата/время (`skills-calculator-date`).
- [x] Задачи чекапа закрыты: `checkup-duplicates`, `checkup-helper-dups`,
      `checkup-single-return` (baseline).
- [~] **111 нарушений «один return»** (baseline, новых нет): чистить файлами,
      не пачкой, с регрессом.
- [x] **Дубли функций**: `try_english` разведён — обёртка в `core/mirro_core.py`
      переименована в `try_english_kb` (ленивый делегат канонической
      `algos.english_kb.try_english`), запись убрана из `tools/duplicates_baseline.json`.
      Осталось: 6 кандидатов (`_words`, `answer`, `explain`, `find`, `load`, `run`).
- [ ] **Память**: сервер ~1.2–1.5 ГБ RAM, агенты до 2 ГБ каждый;
      нужен режим «тонкого» индекса.
- [x] **`units-implied-one`**: вопрос без числа («сколько метров в километре» → 1000 м) —
      правка внесена вручную (3B дважды не уложилась в 600 с), регресс-тест `test_units_implied_one`.

### P3 — наблюдение
- [x] Единый дашборд: `web/mirro-meysto-dashboard.html` + задача планировщика
      `MirroDashboardRefresh` (Ready).
- [x] Ротация логов: `tools/rotate_logs.py` (порог 10 МБ, keep 3, `--dry-run`,
      `--gzip-bak`), тесты `tests/test_rotate_logs.py`, вызов из `tools/night_status.py`.
- [x] Бэкапы: `backups/backup_*.mirro.enc` ~225 МБ, последний 24.12 20:18;
      свободно на D: ~112 ГБ. Нет ретенции старых архивов.
- [x] Русский текст последних 30 понятий (jack…tine) в `algos/ru_descriptions.py`;
      ошибочные пары Викиданных отфильтрованы (`_BAD_WIKI_PAIRS`), smoke 22/22,
      `gap_list`: 0 пробелов; pytest 1161 passed, 1 skipped, ru_eval 155/155.

## Риски
- LLM-патчи даже с зелёными тестами могут ухудшить архитектуру — нужен ручной ревью
  первых 5–10 автокоммитов.
- Демон, агенты и параллельные чаты пишут в один репозиторий: конфликты решаются
  `pull --rebase`, но возможны гонки.
- `self_quiz` использует наивную проверку (стемы/транслитерация); 100% на выборке
  не равно 100% качества.
- Логи ротируются раз в сутки (в утренней сводке); бэкапы копятся без ретенции
  (~225 МБ каждый).
- Локальная 3B нестабильна на сложных правках: запускать только через dry-run,
  тесты и откат.
