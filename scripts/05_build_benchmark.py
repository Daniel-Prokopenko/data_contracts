import argparse
from pathlib import Path

import pandas as pd
import yaml

from utils import canonical_rule_value, ensure_dir, save_csv


def add(rows, table, column, rule_type, rule_value, reason):
    rows.append({
        "table": table,
        "column": column,
        "rule_type": rule_type,
        "rule_value": canonical_rule_value(rule_type, rule_value),
        "label": "accepted",
        "manual_reason": reason,
    })


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    benchmark = yaml.safe_load(open(cfg["paths"]["benchmark_path"], "r", encoding="utf-8"))
    table = benchmark["dataset"]

    rows = []
    for col in benchmark["columns"]:
        name = col["name"]
        if "logicalType" in col:
            add(rows, table, name, "type", col["logicalType"], "human benchmark logical type")
        if col.get("required") is True:
            add(rows, table, name, "not_null", True, "human benchmark required field")
        if col.get("unique") is True:
            add(rows, table, name, "unique", True, "human benchmark unique identifier")
        if col.get("primaryKey") is True:
            add(rows, table, name, "pk_candidate", True, "human benchmark primary key")
        if "pattern" in col:
            add(rows, table, name, "pattern", col["pattern"], "human benchmark stable identifier format")
        if col.get("criticalDataElement") is True:
            add(rows, table, name, "critical_field", True, "human benchmark critical data element")

    for q in benchmark.get("quality_rules", []):
        add(rows, table, q["column"], q["rule_type"], q["rule_value"], "human benchmark quality rule")

    for ref in benchmark.get("references", []):
        add(rows, table, ref["column"], "join_key_candidate", True, f"human benchmark reference to {ref['target']}")

    out_dir = Path(cfg["paths"]["artifacts_dir"]) / "evaluation"
    ensure_dir(str(out_dir))
    out = pd.DataFrame(rows).drop_duplicates()
    save_csv(out, str(out_dir / "benchmark_flat.csv"))
    save_csv(out.rename(columns={"label": "manual_label"}), cfg["paths"]["manual_labels_path"])
    print(f"Saved benchmark_flat.csv and manual labels ({len(out)} rules)")


if __name__ == "__main__":
    main()
