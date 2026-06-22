import argparse
from pathlib import Path

import duckdb
import pandas as pd
import yaml

from utils import ensure_dir, logical_type_from_duckdb, save_csv


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    out_dir = Path(cfg["paths"]["artifacts_dir"]) / "schema"
    ensure_dir(str(out_dir))

    con = duckdb.connect()
    rows = []

    for table in cfg["tables"]:
        table_name = table["name"]
        file_path = Path(cfg["paths"]["data_dir"]) / table["file"]

        desc = con.execute(
            f"DESCRIBE SELECT * FROM read_parquet('{file_path.as_posix()}')"
        ).fetchdf()

        for _, r in desc.iterrows():
            duckdb_type = str(r["column_type"])
            rows.append(
                {
                    "table": table_name,
                    "column": r["column_name"],
                    "duckdb_type": duckdb_type,
                    "logical_type": logical_type_from_duckdb(duckdb_type),
                    "nullable_hint": r.get("null", None),
                    "source_file": table["file"],
                    "configured_primary_key": table.get("primary_key"),
                }
            )

    df = pd.DataFrame(rows)
    save_csv(df, str(out_dir / "schema_catalog.csv"))
    print(f"Saved schema catalog: {out_dir / 'schema_catalog.csv'} ({len(df)} rows)")


if __name__ == "__main__":
    main()
