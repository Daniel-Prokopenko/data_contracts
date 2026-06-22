import argparse
from pathlib import Path

import duckdb
import pandas as pd
import yaml

from utils import ensure_dir, is_boolean_like, is_numeric, logical_type_from_pandas, regex_match_ratio, save_csv

ID_PATTERNS = {
    "hex32": r"[0-9a-f]{32}",
    "sales_line_id": r"SL_\d+",
    "digits8": r"\d{8}",
}


def safe_min(series: pd.Series):
    s = series.dropna()
    return None if len(s) == 0 else s.min()


def safe_max(series: pd.Series):
    s = series.dropna()
    return None if len(s) == 0 else s.max()


def profile_df(table_name: str, df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for col in df.columns:
        s = df[col]
        non_null = s.dropna()
        row = {
            "table": table_name,
            "column": col,
            "row_count": int(len(df)),
            "null_count": int(s.isna().sum()),
            "distinct_count": int(s.nunique(dropna=True)),
            "non_null_ratio": round(float(s.notna().mean()), 6) if len(s) else 0.0,
            "dtype": str(s.dtype),
            "logical_type": logical_type_from_pandas(str(s.dtype)),
            "is_boolean_like": bool(is_boolean_like(s)),
            "hex32_ratio": regex_match_ratio(s, ID_PATTERNS["hex32"]),
            "sales_line_ratio": regex_match_ratio(s, ID_PATTERNS["sales_line_id"]),
            "digits8_ratio": regex_match_ratio(s, ID_PATTERNS["digits8"]),
            "top_values": "",
        }

        if is_numeric(s):
            row["min_value"] = safe_min(s)
            row["max_value"] = safe_max(s)
            if len(s):
                row["negative_count"] = int((s.dropna() < 0).sum())
            else:
                row["negative_count"] = 0
        else:
            vals = non_null.astype(str)
            row["min_value"] = vals.min() if len(vals) else None
            row["max_value"] = vals.max() if len(vals) else None
            row["negative_count"] = None
            top = vals.value_counts().head(20)
            row["top_values"] = "|".join(f"{k}:{int(v)}" for k, v in top.items())

        rows.append(row)
    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    out_dir = Path(cfg["paths"]["artifacts_dir"]) / "profiles"
    ensure_dir(str(out_dir))

    con = duckdb.connect()
    all_profiles = []

    for table in cfg["tables"]:
        table_name = table["name"]
        file_path = Path(cfg["paths"]["data_dir"]) / table["file"]
        print(f"Profiling {table_name} ...")
        df = con.execute(
            f"SELECT * FROM read_parquet('{file_path.as_posix()}')"
        ).fetchdf()
        prof = profile_df(table_name, df)
        save_csv(prof, str(out_dir / f"{table_name.split('.')[-1]}_profile.csv"))
        all_profiles.append(prof)

    all_df = pd.concat(all_profiles, ignore_index=True)
    save_csv(all_df, str(out_dir / "all_profiles.csv"))
    print(f"Saved profile catalog: {out_dir / 'all_profiles.csv'} ({len(all_df)} rows)")


if __name__ == "__main__":
    main()
