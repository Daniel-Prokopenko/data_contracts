import argparse
from pathlib import Path

import pandas as pd
import yaml

from utils import canonical_rule_value, ensure_dir, save_csv


def canonical(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["rule_value"] = [canonical_rule_value(rt, rv) for rt, rv in zip(out["rule_type"], out["rule_value"])]
    return out[["table", "column", "rule_type", "rule_value"]].drop_duplicates()


def key_col(df):
    return df["table"] + "|" + df["column"] + "|" + df["rule_type"] + "|" + df["rule_value"].astype(str)


def calibration_error(candidates: pd.DataFrame, benchmark_keys: set) -> float:
    if len(candidates) == 0:
        return 0.0
    df = candidates.copy()
    df["rule_value"] = [canonical_rule_value(rt, rv) for rt, rv in zip(df["rule_type"], df["rule_value"])]
    df["key"] = key_col(df)
    df["accepted"] = df["key"].isin(benchmark_keys).astype(int)
    bins = [0, 0.6, 0.7, 0.8, 0.9, 1.0001]
    df["bucket"] = pd.cut(df["confidence"], bins=bins, include_lowest=True)
    errors = []
    for _, g in df.groupby("bucket", observed=False):
        if len(g) == 0:
            continue
        errors.append(abs(float(g["confidence"].mean()) - float(g["accepted"].mean())))
    return round(sum(errors) / len(errors), 4) if errors else 0.0


def evaluate(candidates: pd.DataFrame, benchmark: pd.DataFrame):
    c = canonical(candidates)
    b = canonical(benchmark)
    c["key"] = key_col(c)
    b["key"] = key_col(b)
    bkeys = set(b["key"])
    ckeys = set(c["key"])

    tp = c["key"].isin(bkeys).sum()
    fp = (~c["key"].isin(bkeys)).sum()
    fn = (~b["key"].isin(ckeys)).sum()

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    manual_effort = len(c) / tp if tp else None

    high_conf = candidates[candidates["confidence"] >= 0.80]
    hp = canonical(high_conf)
    if len(hp):
        hp["key"] = key_col(hp)
        precision_at_08 = hp["key"].isin(bkeys).mean()
    else:
        precision_at_08 = 0.0

    return {
        "generated_rules": int(len(c)),
        "true_positive": int(tp),
        "false_positive": int(fp),
        "false_negative": int(fn),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "rule_type_coverage": int(c["rule_type"].nunique()),
        "manual_review_effort": round(manual_effort, 4) if manual_effort else None,
        "precision_at_0_80": round(float(precision_at_08), 4),
        "calibration_error": calibration_error(candidates, bkeys),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    base = Path(cfg["paths"]["artifacts_dir"])
    benchmark = pd.read_csv(base / "evaluation" / "benchmark_flat.csv")

    rows = []
    for method in cfg["evaluation"]["target_methods"]:
        cand = pd.read_csv(base / "candidates" / f"{method}_candidates.csv")
        metrics = evaluate(cand, benchmark)
        metrics["method"] = method
        rows.append(metrics)

    out_dir = base / "evaluation"
    ensure_dir(str(out_dir))
    df = pd.DataFrame(rows)
    save_csv(df, str(out_dir / "method_comparison.csv"))
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
