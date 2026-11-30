"""
Step 3 - load parsed files into DuckDB, detect units, run the SQL layer, export for Tableau.
"""
from __future__ import annotations

import math
from pathlib import Path

import duckdb
import pandas as pd

from .spec import DETAILED_COLUMNS, LOT_FLAGS, ORDER_TYPES, SIZE_BUCKETS, SUMMARY_COLUMNS

SQL_FILES = ["01_model.sql", "02_validation.sql", "03_metrics.sql",
             "04_standardized.sql", "05_reconcile_summary.sql", "06_sensitivity.sql",
             "07_standardized_by_tier.sql", "08_standardized_sensitivity.sql"]

EXPORT_TABLES = ["summary_units", "agg_cells", "firm_month_metrics", "firm_month_ranks", "rank_flip",
                 "standardized_metrics", "validation_results", "coverage_by_firm_month",
                 "unit_detection", "summary_reconciliation", "summary_reconciliation_scorecard",
                 "sensitivity", "top10_symbols", "standardized_by_tier", "tier_mix", "standardized_sensitivity"]


def _x(con, sql: str):
    """Run a statement and drain its result (DuckDB 2.x refuses new work while a result is open)."""
    return con.execute(sql).fetchall()


def _duck_type(t: str) -> str:
    return {"str": "VARCHAR", "int": "BIGINT", "num": "DOUBLE"}[t]


def _load_parquet_or_empty(con, table: str, folder: Path, spec) -> int:
    files = sorted(folder.glob("*.parquet"))
    if files:
        glob = str(folder / "*.parquet")
        _x(con, f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM read_parquet('{glob}', union_by_name=true)")
    else:
        cols = ", ".join(["source_file VARCHAR", "line_no BIGINT"] +
                         [f"{c} {_duck_type(t)}" for _, c, t in spec])
        _x(con, f"CREATE OR REPLACE TABLE {table} ({cols})")
    return _x(con, f"SELECT COUNT(*) FROM {table}")[0][0]


def _load_dims(con, firms_csv: Path, sp500_csv: Path) -> None:
    firms = pd.read_csv(firms_csv)
    firms["reporter_id"] = firms["reporter_id"].str.upper().str.strip()
    firms["include_in_core"] = firms["include_in_core"].astype(str).str.lower().eq("true")
    con.register("firms_df", firms)
    _x(con, "CREATE OR REPLACE TABLE dim_firm AS SELECT * FROM firms_df")

    ot = pd.DataFrame([{"order_type": k, "order_type_label": v[0], "is_core_retail": v[1]}
                       for k, v in ORDER_TYPES.items()])
    sb = pd.DataFrame([{"size_bucket": k, "size_label": v[0], "lo": v[1], "hi": v[2], "size_sort": v[3]}
                       for k, v in SIZE_BUCKETS.items()])
    lf = pd.DataFrame([{"lot_flag": k, "lot_label": v} for k, v in LOT_FLAGS.items()])
    for name, df in [("dim_order_type", ot), ("dim_size_bucket", sb), ("dim_lot_flag", lf)]:
        con.register(f"{name}_df", df)
        _x(con, f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM {name}_df")

    if sp500_csv.exists():
        sp = pd.read_csv(sp500_csv)
        col = next(c for c in sp.columns if c.strip().lower() == "symbol")
        sp["symbol"] = sp[col].astype(str).str.upper().str.strip()
        con.register("sp_df", sp[["symbol"]].drop_duplicates())
        _x(con, "CREATE OR REPLACE TABLE sp500_members AS SELECT * FROM sp_df")
    else:
        _x(con, "CREATE OR REPLACE TABLE sp500_members (symbol VARCHAR)")


def _nearest(value: float | None, candidates: list[float]) -> float | None:
    if value is None or value <= 0 or math.isnan(value):
        return None
    return min(candidates, key=lambda c: abs(math.log10(value) - math.log10(c)))


def _detect_units(con) -> pd.DataFrame:
    """
    Firms may write 'percentage' fields as percent (45.2), fraction (0.452) or bps.
    Compare each reported field to the same quantity rebuilt from dollar columns.
    """
    det = con.execute("""
        SELECT reporter_id,
               median(eq_pct / NULLIF(avg_eff_spread / NULLIF(avg_quoted_spread, 0), 0))   AS eq_ratio_median,
               median(avg_eff_spread_pct / NULLIF(avg_eff_spread / NULLIF(avg_midpoint, 0), 0)) AS effpct_ratio_median,
               COUNT(*) AS n_rows_used
        FROM raw_detailed
        WHERE avg_quoted_spread > 0 AND avg_midpoint > 0 AND abs(avg_eff_spread) > 1e-9
          AND eq_pct IS NOT NULL AND avg_eff_spread_pct IS NOT NULL
        GROUP BY 1
    """).df()
    all_reporters = con.execute("SELECT DISTINCT reporter_id FROM raw_detailed").df()
    det = all_reporters.merge(det, on="reporter_id", how="left")
    rows = []
    for _, r in det.iterrows():
        eq_unit = _nearest(r.get("eq_ratio_median"), [1.0, 100.0])
        ef_unit = _nearest(r.get("effpct_ratio_median"), [1.0, 100.0, 10_000.0])
        basis = "detected" if (eq_unit and ef_unit) else "assumed_percent"
        eq_unit = eq_unit or 100.0
        ef_unit = ef_unit or 100.0
        rows.append({
            "reporter_id": r["reporter_id"],
            "eq_ratio_median": r.get("eq_ratio_median"),
            "eq_units": {1.0: "fraction", 100.0: "percent"}[eq_unit],
            "eq_to_fraction": 1.0 / eq_unit,
            "effpct_ratio_median": r.get("effpct_ratio_median"),
            "effpct_units": {1.0: "fraction", 100.0: "percent", 10_000.0: "bps"}[ef_unit],
            "effpct_to_bps": 10_000.0 / ef_unit,
            "n_rows_used": r.get("n_rows_used"),
            "basis": basis,
        })
    out = pd.DataFrame(rows, columns=["reporter_id", "eq_ratio_median", "eq_units", "eq_to_fraction",
                                      "effpct_ratio_median", "effpct_units", "effpct_to_bps",
                                      "n_rows_used", "basis"])
    con.register("units_df", out)
    _x(con, "CREATE OR REPLACE TABLE unit_detection AS SELECT * FROM units_df")
    _x(con, "CREATE OR REPLACE TABLE unit_scale AS SELECT reporter_id, eq_to_fraction, effpct_to_bps FROM unit_detection")
    return out


def build(project: Path) -> Path:
    out_dir = project / "output"
    out_dir.mkdir(exist_ok=True)
    db_path = out_dir / "rule605.duckdb"
    con = duckdb.connect(str(db_path))
    n_det = _load_parquet_or_empty(con, "raw_detailed", project / "data/clean/detailed", DETAILED_COLUMNS)
    n_sum = _load_parquet_or_empty(con, "raw_summary", project / "data/clean/summary", SUMMARY_COLUMNS)
    print(f"[build] raw_detailed={n_det:,} rows, raw_summary={n_sum:,} rows")
    _load_dims(con, project / "config/firms.csv", project / "config/sp500_members.csv")
    units = _detect_units(con)
    print("[build] unit detection:")
    print(units[["reporter_id", "eq_units", "effpct_units", "basis", "n_rows_used"]].to_string(index=False))

    # Summary reports: the SEC spec says "percentage", but real files use fractions
    # (0.9997 = 99.97%). Detect per firm so the reconciliation compares like with like.
    _x(con, """
        CREATE OR REPLACE TABLE summary_units AS
        SELECT reporter_id,
               CASE WHEN MAX(pct_price_improved) <= 1.000001 THEN 100.0 ELSE 1.0 END AS pct_to_percent,
               CASE WHEN MAX(pct_price_improved) <= 1.000001 THEN 'fraction' ELSE 'percent' END AS units
        FROM raw_summary GROUP BY 1
    """)
    su = con.execute("SELECT * FROM summary_units ORDER BY 1").df()
    if not su.empty:
        print("[build] summary-report units: " + ", ".join(f"{r.reporter_id}={r.units}" for r in su.itertuples()))

    for f in SQL_FILES:
        _x(con, (project / "sql" / f).read_text())
        print(f"[build] ran sql/{f}")

    val = con.execute("SELECT * FROM validation_results ORDER BY check_id").df()
    pd.set_option("display.width", 200)
    pd.set_option("display.max_colwidth", 60)
    print("\n[build] validation results")
    print(val[["check_id", "severity", "n_fail", "n_checked", "example"]].to_string(index=False))

    tab = out_dir / "tableau"
    tab.mkdir(exist_ok=True)
    for t in EXPORT_TABLES:
        _x(con, f"COPY (SELECT * FROM {t}) TO '{tab / (t + '.csv')}' (HEADER, DELIMITER ',')")
    print(f"\n[build] exported {len(EXPORT_TABLES)} tables to {tab}")
    con.close()
    return db_path
