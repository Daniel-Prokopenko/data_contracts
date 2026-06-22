import argparse
from pathlib import Path

import pandas as pd
import yaml

from utils import canonical_rule_value, ensure_dir


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--method", default="M6")
    args = parser.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    target_table = cfg["target_table"]
    base = Path(cfg["paths"]["artifacts_dir"])
    candidates = pd.read_csv(base / "candidates" / f"{args.method}_candidates.csv")
    threshold = cfg["evaluation"]["candidate_threshold"]
    strong_pk_threshold = cfg["evaluation"].get("strong_pk_threshold", 0.85)

    accepted = candidates[candidates["confidence"] >= threshold].copy()

    by_col = {}
    for _, r in accepted.iterrows():
        col = r["column"]
        by_col.setdefault(col, {"name": col, "quality": [], "customProperties": []})
        rule_value = canonical_rule_value(r["rule_type"], r["rule_value"])
        evidence = {"method": args.method, "confidence": float(r["confidence"]), "evidence": r["evidence"]}

        if r["rule_type"] == "type":
            by_col[col]["logicalType"] = rule_value
        elif r["rule_type"] == "not_null":
            by_col[col]["required"] = True
            by_col[col]["quality"].append({"metric": "nullValues", "mustBe": 0, "dimension": "completeness"})
        elif r["rule_type"] == "unique":
            by_col[col]["unique"] = True
            by_col[col]["quality"].append({"metric": "duplicateValues", "mustBe": 0, "dimension": "uniqueness"})
        elif r["rule_type"] == "pk_candidate" and float(r["confidence"]) >= strong_pk_threshold:
            by_col[col]["primaryKey"] = True
        elif r["rule_type"] == "pattern":
            by_col[col]["quality"].append({"metric": "invalidValues", "mustBe": 0, "dimension": "validity", "arguments": {"pattern": rule_value}})
        elif r["rule_type"] == "allowed_values_candidate":
            by_col[col]["quality"].append({"metric": "invalidValues", "mustBe": 0, "dimension": "validity", "arguments": {"observedValues": rule_value}})
        elif r["rule_type"] == "non_negative":
            by_col[col]["quality"].append({"type": "sql", "mustBe": 0, "dimension": "validity", "query": f"SELECT COUNT(*) FROM {target_table} WHERE {col} < 0"})
        elif r["rule_type"] == "critical_field" and float(r["confidence"]) >= 0.70:
            by_col[col]["criticalDataElement"] = True
        elif r["rule_type"] in {"join_key_candidate", "grain_candidate"}:
            by_col[col]["customProperties"].append({"property": r["rule_type"], "value": True})

        by_col[col]["customProperties"].append({"property": "inference", "value": evidence})

    columns = []
    for value in by_col.values():
        if not value["quality"]:
            value.pop("quality")
        if not value["customProperties"]:
            value.pop("customProperties")
        columns.append(value)

    doc = {
        "apiVersion": "v3.1.0",
        "kind": "DataContract",
        "id": "gold.fct_sales.generated",
        "name": "Generated contract for gold.fct_sales",
        "version": "1.0.0",
        "status": "draft",
        "domain": "ecommerce",
        "schema": [
            {
                "id": "fct_sales",
                "name": "fct_sales",
                "physicalName": "fct_sales",
                "logicalType": "object",
                "physicalType": "table",
                "dataGranularityDescription": "One row represents one sales line in the Gold analytical mart.",
                "properties": columns,
            }
        ],
    }

    out_dir = base / "contracts"
    ensure_dir(str(out_dir))
    out_file = out_dir / f"fct_sales_{args.method}.yaml"
    with open(out_file, "w", encoding="utf-8") as f:
        yaml.safe_dump(doc, f, allow_unicode=True, sort_keys=False)
    print(f"Saved contract: {out_file}")


if __name__ == "__main__":
    main()
