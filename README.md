# Data Contract Inference Pipeline

Цей архів містить технічну частину дипломної роботи з дослідження методів формування Data Contracts на основі схеми даних, профілювання реляційних таблиць і аналізу SQL Workload.

## Мета проєкту

Проєкт порівнює чотири методи формування правил-кандидатів для Data Contract:

- **M1 — schema-only**: формує базові структурні правила на основі схеми таблиць.
- **M2 — profiling-only**: формує правила на основі фактичних характеристик даних.
- **M3 — SQLW-only**: формує сигнали використання на основі SQL-запитів.
- **M6 — combined**: поєднує сигнали M1, M2 і M3.

Результати методів порівнюються з ручним benchmark для таблиці `gold.fct_sales`.

## Структура архіву

```text
config/        налаштування pipeline
data/          вхідні parquet-файли та SQL Workload
benchmarks/    ручна розмітка benchmark
scripts/       Python-скрипти для запуску етапів pipeline
notebooks/     інтерактивний ноутбук із покроковим запуском
artifacts/     згенеровані проміжні та фінальні результати
requirements.txt
```

## Основні результати

Порівняння методів зберігається у файлі:

```text
artifacts/evaluation/method_comparison.csv
```

Ручний benchmark у плоскому форматі:

```text
artifacts/evaluation/benchmark_flat.csv
```

Згенерований ODCS-style контракт для методу M6:

```text
artifacts/contracts/fct_sales_M6.yaml
```

## Запуск

Перед запуском потрібно встановити залежності:

```bash
pip install -r requirements.txt
```

Повний pipeline запускається командою:

```bash
python scripts/run_all.py
```

Альтернативно можна відкрити ноутбук:

```text
notebooks/contract_pipeline.ipynb
```

і виконати кроки послідовно.
