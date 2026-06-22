# Інструкція запуску

## 1. Підготовка середовища

Рекомендовано запускати проєкт у віртуальному середовищі Python.

```bash
python -m venv .venv
```

Активація середовища у Windows:

```bash
.venv\\Scripts\\activate
```

Активація середовища у Linux/macOS:

```bash
source .venv/bin/activate
```

Після цього потрібно встановити залежності:

```bash
pip install -r requirements.txt
```

## 2. Повний запуск pipeline

```bash
python scripts/run_all.py
```

Після запуску результати будуть збережені в папці `artifacts/`.

## 3. Покроковий запуск

За потреби окремі етапи можна запускати вручну:

```bash
python scripts/01_extract_schema.py --config config/settings.yaml
python scripts/02_profile_tables.py --config config/settings.yaml
python scripts/03_parse_workload.py --config config/settings.yaml
python scripts/04_generate_candidates.py --config config/settings.yaml
python scripts/05_build_benchmark.py --config config/settings.yaml
python scripts/06_evaluate_methods.py --config config/settings.yaml
python scripts/07_render_contract.py --config config/settings.yaml --method M6
```

## 4. Перевірка результатів

Основні файли для перевірки:

```text
artifacts/candidates/M1_candidates.csv
artifacts/candidates/M2_candidates.csv
artifacts/candidates/M3_candidates.csv
artifacts/candidates/M6_candidates.csv
artifacts/evaluation/method_comparison.csv
artifacts/contracts/fct_sales_M6.yaml
```

## 5. Ноутбук

Для демонстрації та пояснення логіки роботи можна використати ноутбук:

```text
notebooks/contract_pipeline.ipynb
```

Він містить покроковий запуск, перегляд проміжних результатів, таблиць і графіків.
