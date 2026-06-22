import argparse
import collections
import re
from pathlib import Path

import pandas as pd
import yaml

from utils import ensure_dir, normalize_sql, save_csv

KEYWORDS = {"WHERE", "GROUP", "ORDER", "JOIN", "ON", "HAVING", "LIMIT", "INNER", "LEFT", "RIGHT", "FULL", "CROSS", "OUTER"}


def split_queries(sql_text: str):
    """Split workload into SQL statements.

    The workload contains comments before almost every query. The previous
    version skipped chunks that started with comments, so column_usage.csv
    became empty. We first remove comments from each chunk, then keep only
    non-empty SQL statements.
    """
    queries = []
    for chunk in sql_text.split(";"):
        cleaned = normalize_sql(chunk)
        if cleaned:
            queries.append(cleaned)
    return queries


def load_known_columns(cfg):
    schema_path = Path(cfg["paths"]["artifacts_dir"]) / "schema" / "schema_catalog.csv"
    if not schema_path.exists():
        return {}, {}
    schema = pd.read_csv(schema_path)
    table_cols = {t: set(g["column"].tolist()) for t, g in schema.groupby("table")}
    col_to_tables = collections.defaultdict(set)
    for t, cols in table_cols.items():
        for c in cols:
            col_to_tables[c].add(t)
    return table_cols, col_to_tables


def extract_alias_map(norm: str):
    alias_map = {}
    table_pattern = r"\b(FROM|JOIN)\s+([a-zA-Z0-9_.]+)(?:\s+(?:AS\s+)?([a-zA-Z_][a-zA-Z0-9_]*))?"
    for m in re.finditer(table_pattern, norm, flags=re.I):
        table, alias = m.group(2), m.group(3)
        alias_map[table] = table
        alias_map[table.split(".")[-1]] = table
        if alias and alias.upper() not in KEYWORDS:
            alias_map[alias] = table
    return alias_map


def count_qualified_refs(text, alias_map, counter):
    for ref in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)", text):
        alias, col = ref.groups()
        table = alias_map.get(alias)
        if table:
            counter[f"{table}.{col}"] += 1


def count_unqualified_refs(text, alias_map, table_cols, col_to_tables, counter):
    referenced_tables = set(alias_map.values())
    if not referenced_tables:
        return
    for col in set(re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", text)):
        if col.upper() in KEYWORDS or col.upper() in {"SELECT", "FROM", "AND", "OR", "AS", "CASE", "WHEN", "THEN", "ELSE", "END", "TRUE", "FALSE", "NULL", "DISTINCT"}:
            continue
        possible = [t for t in col_to_tables.get(col, set()) if t in referenced_tables]
        if len(possible) == 1:
            counter[f"{possible[0]}.{col}"] += 1
        elif len(referenced_tables) == 1:
            t = list(referenced_tables)[0]
            if col in table_cols.get(t, set()):
                counter[f"{t}.{col}"] += 1


def parse_query(query: str, table_cols, col_to_tables):
    norm = normalize_sql(query)
    alias_map = extract_alias_map(norm)
    counters = {k: collections.Counter() for k in [
        "select_count", "where_count", "group_by_count", "join_count", "aggregation_count", "count_distinct_count"
    ]}

    clauses = {
        "select_count": re.search(r"\bSELECT\b(.*)\bFROM\b", norm, flags=re.I),
        "where_count": re.search(r"\bWHERE\b(.*?)(GROUP BY|ORDER BY|HAVING|LIMIT|$)", norm, flags=re.I),
        "group_by_count": re.search(r"\bGROUP BY\b(.*?)(ORDER BY|HAVING|LIMIT|$)", norm, flags=re.I),
    }

    for bucket, match in clauses.items():
        txt = match.group(1) if match else ""
        count_qualified_refs(txt, alias_map, counters[bucket])
        count_unqualified_refs(txt, alias_map, table_cols, col_to_tables, counters[bucket])

    for match in re.finditer(r"\bON\b(.*?)(JOIN|WHERE|GROUP BY|ORDER BY|HAVING|LIMIT|$)", norm, flags=re.I):
        txt = match.group(1)
        count_qualified_refs(txt, alias_map, counters["join_count"])
        count_unqualified_refs(txt, alias_map, table_cols, col_to_tables, counters["join_count"])

    for func in ["SUM", "AVG", "MIN", "MAX", "COUNT"]:
        for match in re.finditer(rf"{func}\s*\(\s*(DISTINCT\s+)?(?:([A-Za-z_][A-Za-z0-9_]*)\.)?([A-Za-z_][A-Za-z0-9_]*)", norm, flags=re.I):
            alias, col = match.group(2), match.group(3)
            if col == "*":
                continue
            table = alias_map.get(alias) if alias else None
            if not table:
                referenced_tables = set(alias_map.values())
                possible = [t for t in col_to_tables.get(col, set()) if t in referenced_tables]
                if len(possible) == 1:
                    table = possible[0]
                elif len(referenced_tables) == 1:
                    table = list(referenced_tables)[0]
            if table:
                counters["aggregation_count"][f"{table}.{col}"] += 1
                if match.group(1):
                    counters["count_distinct_count"][f"{table}.{col}"] += 1

    return norm, counters


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    out_dir = Path(cfg["paths"]["artifacts_dir"]) / "workload"
    ensure_dir(str(out_dir))
    table_cols, col_to_tables = load_known_columns(cfg)

    sql_text = open(cfg["paths"]["workload_sql"], "r", encoding="utf-8").read()
    queries = split_queries(sql_text)

    totals = collections.defaultdict(collections.Counter)
    query_rows = []

    for i, q in enumerate(queries, start=1):
        norm, counters = parse_query(q, table_cols, col_to_tables)
        query_rows.append({
            "query_id": f"Q{i:02d}",
            "sql": norm,
            "has_join": bool(re.search(r"\bJOIN\b", norm, flags=re.I)),
            "has_where": bool(re.search(r"\bWHERE\b", norm, flags=re.I)),
            "has_group_by": bool(re.search(r"\bGROUP BY\b", norm, flags=re.I)),
            "has_having": bool(re.search(r"\bHAVING\b", norm, flags=re.I)),
            "has_limit": bool(re.search(r"\bLIMIT\b", norm, flags=re.I)),
        })
        for bucket, cnt in counters.items():
            totals[bucket].update(cnt)

    rows = []
    all_cols = set()
    for bucket in totals.values():
        all_cols.update(bucket.keys())

    for col in sorted(all_cols):
        rows.append({
            "column": col,
            "select_count": totals["select_count"][col],
            "where_count": totals["where_count"][col],
            "group_by_count": totals["group_by_count"][col],
            "join_count": totals["join_count"][col],
            "aggregation_count": totals["aggregation_count"][col],
            "count_distinct_count": totals["count_distinct_count"][col],
        })

    query_columns = ["query_id", "sql", "has_join", "has_where", "has_group_by", "has_having", "has_limit"]
    usage_columns = [
        "column", "select_count", "where_count", "group_by_count",
        "join_count", "aggregation_count", "count_distinct_count"
    ]

    save_csv(pd.DataFrame(query_rows, columns=query_columns), str(out_dir / "query_inventory.csv"))
    save_csv(pd.DataFrame(rows, columns=usage_columns), str(out_dir / "column_usage.csv"))
    print(f"Saved SQL workload artifacts to {out_dir}")


if __name__ == "__main__":
    main()
