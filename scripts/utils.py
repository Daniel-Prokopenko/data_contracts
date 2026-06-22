import json
import math
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd


def ensure_dir(path: str) -> None:
    Path(path).mkdir(parents=True, exist_ok=True)


def save_json(obj: Any, path: str) -> None:
    ensure_dir(str(Path(path).parent))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def save_csv(df: pd.DataFrame, path: str) -> None:
    ensure_dir(str(Path(path).parent))
    df.to_csv(path, index=False)


def data_support(row_count: int) -> float:
    """Volume support: prevents tiny tables from producing overconfident rules."""
    if row_count <= 0:
        return 0.0
    return round(min(math.log10(row_count) / 5, 1.0), 4)


def cardinality_score(distinct_count: int, max_domain_size: int = 20) -> float:
    return round(max(0.0, 1.0 - min(distinct_count / float(max_domain_size), 1.0)), 4)


def regex_match_ratio(series: pd.Series, pattern: str) -> float:
    values = series.dropna().astype(str)
    if len(values) == 0:
        return 0.0
    return round(float(values.str.fullmatch(pattern).mean()), 4)


def is_numeric(series: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(series)


def is_boolean_like(series: pd.Series) -> bool:
    values = set(series.dropna().unique().tolist())
    return values.issubset({False, True, 0, 1}) and len(values) > 0


def normalize_sql(sql: str) -> str:
    sql = re.sub(r"--.*", "", sql)
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.S)
    sql = re.sub(r"\s+", " ", sql).strip()
    return sql


def split_table_column(ref: str):
    parts = str(ref).split(".")
    if len(parts) < 2:
        return None, ref
    return ".".join(parts[:-1]), parts[-1]


def logical_type_from_duckdb(duckdb_type: str) -> str:
    t = str(duckdb_type).upper()
    if "TIMESTAMP" in t:
        return "timestamp"
    if t == "DATE" or "DATE" in t:
        return "date"
    if any(x in t for x in ["INT", "BIGINT", "SMALLINT", "TINYINT"]):
        return "integer"
    if any(x in t for x in ["DOUBLE", "FLOAT", "DECIMAL", "NUMERIC", "REAL"]):
        return "double"
    if "BOOL" in t:
        return "boolean"
    return "string"


def logical_type_from_pandas(dtype: str) -> str:
    t = str(dtype).lower()
    if "datetime" in t:
        return "timestamp"
    if "date" in t:
        return "date"
    if "bool" in t:
        return "boolean"
    if "int" in t:
        return "integer"
    if "float" in t:
        return "double"
    return "string"


def canonical_rule_value(rule_type: str, value: Any) -> str:
    """Normalizes values so candidates and benchmark can be compared."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    s = str(value).strip()
    if rule_type == "type":
        s = logical_type_from_duckdb(s)
    if rule_type in {"not_null", "unique", "pk_candidate", "critical_field", "join_key_candidate", "grain_candidate"}:
        if s.lower() in {"true", "1", "yes"}:
            return "true"
        if s.lower() in {"false", "0", "no"}:
            return "false"
    return s
