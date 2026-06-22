import argparse
from pathlib import Path

import pandas as pd
import yaml

from utils import cardinality_score, data_support, ensure_dir, logical_type_from_pandas, save_csv

WORKLOAD_COLUMNS = [
    "column", "select_count", "where_count", "group_by_count",
    "join_count", "aggregation_count", "count_distinct_count"
]


def read_workload_csv(path):
    """Read workload usage safely even if parser produced no usage rows."""
    try:
        return pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame(columns=WORKLOAD_COLUMNS)



def conf_not_null(row):
    return round((1 - row["null_count"] / row["row_count"]) * data_support(row["row_count"]), 4)


def conf_unique(row):
    if row["row_count"] == 0:
        return 0.0
    unique_ratio = row["distinct_count"] / row["row_count"]
    non_null_ratio = 1 - row["null_count"] / row["row_count"]
    return round(unique_ratio * non_null_ratio * data_support(row["row_count"]), 4)


def conf_pk_m2(row, pattern_bonus=0.0):
    if row["row_count"] == 0:
        return 0.0
    unique_ratio = row["distinct_count"] / row["row_count"]
    non_null_ratio = 1 - row["null_count"] / row["row_count"]
    base = (0.55 * unique_ratio + 0.35 * non_null_ratio + 0.10 * pattern_bonus)
    return round(min(base * data_support(row["row_count"]), 0.70), 4)


def conf_pk_m6(row, sql_join_usage, sql_grain_usage, pattern_bonus=0.0):
    if row["row_count"] == 0:
        return 0.0
    unique_ratio = row["distinct_count"] / row["row_count"]
    non_null_ratio = 1 - row["null_count"] / row["row_count"]
    base = (
        0.35 * unique_ratio +
        0.25 * non_null_ratio +
        0.30 * sql_join_usage +
        0.10 * max(sql_grain_usage, pattern_bonus)
    )
    return round(base * data_support(row["row_count"]), 4)


def conf_allowed_values(row, sql_category_usage):
    if row["row_count"] == 0:
        return 0.0
    non_null_ratio = 1 - row["null_count"] / row["row_count"]
    card = cardinality_score(row["distinct_count"])
    score = (0.50 * card + 0.30 * sql_category_usage + 0.20 * non_null_ratio)
    return round(score * data_support(row["row_count"]), 4)


def conf_non_negative(row, sql_range_usage=0.0):
    try:
        min_value = float(row["min_value"])
    except (TypeError, ValueError):
        return 0.0
    non_negative_ratio = 1.0 if min_value >= 0 else 0.0
    score = (0.80 * non_negative_ratio + 0.20 * sql_range_usage)
    return round(score * data_support(row["row_count"]), 4)


def make_rule(method, table, column, rule_type, rule_value, confidence, evidence):
    return {
        "method": method,
        "table": table,
        "column": column,
        "rule_type": rule_type,
        "rule_value": rule_value,
        "confidence": round(float(confidence), 4),
        "evidence": evidence,
    }


def build_candidates_m1(schema_df, target_table):
    rows = []
    sdf = schema_df[schema_df["table"] == target_table]
    for _, r in sdf.iterrows():
        rows.append(make_rule("M1", r["table"], r["column"], "type", r.get("logical_type", r["duckdb_type"]), 1.0, "schema"))
    return pd.DataFrame(rows)


def build_candidates_m2(profile_df, target_table):
    rows = []
    pdf = profile_df[profile_df["table"] == target_table].copy()

    for _, r in pdf.iterrows():
        rows.append(make_rule("M2", r["table"], r["column"], "type", r.get("logical_type", logical_type_from_pandas(r["dtype"])), 0.95, "profiling_dtype"))

        nn = conf_not_null(r)
        if r["null_count"] == 0 and nn >= 0.70:
            rows.append(make_rule("M2", r["table"], r["column"], "not_null", True, nn, "null_count=0"))

        uq = conf_unique(r)
        if uq >= 0.99:
            rows.append(make_rule("M2", r["table"], r["column"], "unique", True, uq, "distinct_count=row_count and null_count=0"))

        pattern_bonus = max(float(r.get("hex32_ratio", 0) or 0), float(r.get("sales_line_ratio", 0) or 0), float(r.get("digits8_ratio", 0) or 0))
        pk = conf_pk_m2(r, pattern_bonus=pattern_bonus)
        if pk >= 0.70:
            rows.append(make_rule("M2", r["table"], r["column"], "pk_candidate", True, pk, "profiling_only"))

        if r["distinct_count"] <= 10:
            av = conf_allowed_values(r, sql_category_usage=0.0)
            if av >= 0.70:
                rows.append(make_rule("M2", r["table"], r["column"], "allowed_values_candidate", str(r.get("top_values", "")), av, "low_cardinality"))

        if str(r.get("logical_type", r.get("dtype", ""))).lower() in {"integer", "double"} or str(r["dtype"]).startswith(("int", "float")):
            nnr = conf_non_negative(r, sql_range_usage=0.0)
            if nnr >= 0.70:
                rows.append(make_rule("M2", r["table"], r["column"], "non_negative", ">= 0", nnr, "observed_min>=0"))

        if float(r.get("hex32_ratio", 0) or 0) == 1.0:
            rows.append(make_rule("M2", r["table"], r["column"], "pattern", "[0-9a-f]{32}", 1.0, "regex_match_ratio=1.0"))
        if float(r.get("sales_line_ratio", 0) or 0) == 1.0:
            rows.append(make_rule("M2", r["table"], r["column"], "pattern", "SL_\\d+", 1.0, "regex_match_ratio=1.0"))
        if float(r.get("digits8_ratio", 0) or 0) == 1.0:
            rows.append(make_rule("M2", r["table"], r["column"], "pattern", "\\d{8}", 1.0, "regex_match_ratio=1.0"))

    return pd.DataFrame(rows)


def build_candidates_m3(workload_df, target_table):
    rows = []
    output_columns = ["method", "table", "column", "rule_type", "rule_value", "confidence", "evidence"]
    if workload_df is None or workload_df.empty or "column" not in workload_df.columns:
        return pd.DataFrame(columns=output_columns)
    prefix = f"{target_table}."
    wdf = workload_df[workload_df["column"].str.startswith(prefix, na=False)].copy()
    wdf["simple_column"] = wdf["column"].str.replace(prefix, "", regex=False)

    for _, r in wdf.iterrows():
        usage = (
            0.15 * min(r["select_count"] / 10, 1.0) +
            0.20 * min(r["where_count"] / 5, 1.0) +
            0.30 * min(r["join_count"] / 3, 1.0) +
            0.20 * min(r["group_by_count"] / 3, 1.0) +
            0.15 * min(r["aggregation_count"] / 3, 1.0)
        )
        if usage >= 0.70:
            rows.append(make_rule("M3", target_table, r["simple_column"], "critical_field", True, usage, "sql_usage"))

        if r["join_count"] > 0:
            score = min(r["join_count"] / 3, 1.0)
            rows.append(make_rule("M3", target_table, r["simple_column"], "join_key_candidate", True, score, "join_usage"))

        if r["group_by_count"] > 0 or r["count_distinct_count"] > 0:
            score = min((r["group_by_count"] + r["count_distinct_count"]) / 5, 1.0)
            rows.append(make_rule("M3", target_table, r["simple_column"], "grain_candidate", True, score, "group_by_or_count_distinct"))

    return pd.DataFrame(rows, columns=output_columns)


def build_candidates_m6(schema_df, profile_df, workload_df, target_table):
    m1 = build_candidates_m1(schema_df, target_table).assign(method="M6")
    m2 = build_candidates_m2(profile_df, target_table).assign(method="M6")
    m3 = build_candidates_m3(workload_df, target_table).assign(method="M6")

    pdf = profile_df[profile_df["table"] == target_table].copy()
    prefix = f"{target_table}."
    wdf = workload_df[workload_df["column"].str.startswith(prefix, na=False)].copy()
    wdf["simple_column"] = wdf["column"].str.replace(prefix, "", regex=False)

    extra = []
    for _, r in pdf.iterrows():
        ws = wdf[wdf["simple_column"] == r["column"]]
        sql_join_usage = min(float(ws["join_count"].sum()) / 3, 1.0) if len(ws) else 0.0
        sql_grain_usage = min(float(ws["group_by_count"].sum() + ws["count_distinct_count"].sum()) / 5, 1.0) if len(ws) else 0.0
        sql_category_usage = min(float(ws["where_count"].sum() + ws["group_by_count"].sum()) / 5, 1.0) if len(ws) else 0.0
        pattern_bonus = max(float(r.get("hex32_ratio", 0) or 0), float(r.get("sales_line_ratio", 0) or 0), float(r.get("digits8_ratio", 0) or 0))

        pk = conf_pk_m6(r, sql_join_usage, sql_grain_usage, pattern_bonus)
        if pk >= 0.70:
            extra.append(make_rule("M6", target_table, r["column"], "pk_candidate", True, pk, "profiling+sql"))

        av = conf_allowed_values(r, sql_category_usage)
        if r["distinct_count"] <= 10 and av >= 0.70:
            extra.append(make_rule("M6", target_table, r["column"], "allowed_values_candidate", str(r.get("top_values", "")), av, "profiling+sql"))

    extra_df = pd.DataFrame(extra)
    out = pd.concat([m1, m2, m3, extra_df], ignore_index=True)
    return out.drop_duplicates(subset=["method", "table", "column", "rule_type", "rule_value"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    target_table = cfg["target_table"]
    base = Path(cfg["paths"]["artifacts_dir"])

    schema_df = pd.read_csv(base / "schema" / "schema_catalog.csv")
    profile_df = pd.read_csv(base / "profiles" / "all_profiles.csv")
    workload_df = read_workload_csv(base / "workload" / "column_usage.csv")

    out_dir = base / "candidates"
    ensure_dir(str(out_dir))

    generators = {
        "M1": build_candidates_m1(schema_df, target_table),
        "M2": build_candidates_m2(profile_df, target_table),
        "M3": build_candidates_m3(workload_df, target_table),
        "M6": build_candidates_m6(schema_df, profile_df, workload_df, target_table),
    }
    for method, df in generators.items():
        save_csv(df, str(out_dir / f"{method}_candidates.csv"))
        print(f"Saved {method}: {len(df)} candidate rules")


if __name__ == "__main__":
    main()
