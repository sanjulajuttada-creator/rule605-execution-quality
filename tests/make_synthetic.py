"""
Generate FAKE Rule 605 files that follow the amended layout, with planted problems,
so the pipeline can be tested before real downloads exist.

The numbers are invented. Do not analyze them or quote them anywhere.

Planted problems (each should be caught or handled by the pipeline):
  CDRG  zip named TCDRG{m}.zip, CRLF line endings, one negative quoted spread
  NITE  trailing pipe on every row; summary E/Q computed as an average of ratios
  HRTF  header row in the detailed file
  JNST  file named {m}JNST.zip, header row, one row with a missing field
  ETMM  one duplicated row
  SOHO  plain .txt, percentage fields written as fractions, an 'N/A' in a numeric cell
  JSJX  single-dealer platform (should be excluded from the core comparison)
  plus: a PDF to ignore and a legacy-format file to flag
"""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from rule605.spec import DETAILED_COLUMNS, SUMMARY_COLUMNS  # noqa: E402

RNG = np.random.default_rng(42)
MONTHS = [202608, 202609]
SIZES = [0, 250, 1000, 5000, 10000, 20000, 50000]
SIZE_RANGE = {0: (20, 250), 250: (250, 1000), 1000: (1000, 5000), 5000: (5000, 10000),
              10000: (10000, 20000), 20000: (20000, 50000), 50000: (50000, 200000)}
# invented firm traits: base E/Q, how much worse E/Q gets in cheap stocks, coverage, ticket-size tilt
FIRMS = {
    "CDRG": dict(base=0.46, cheap=0.10, coverage=1.00, small_tilt=0.0, volume=5.0),
    "NITE": dict(base=0.50, cheap=0.10, coverage=0.95, small_tilt=0.0, volume=3.0),
    "HRTF": dict(base=0.40, cheap=0.25, coverage=0.90, small_tilt=0.3, volume=1.6),
    "JNST": dict(base=0.49, cheap=0.12, coverage=0.85, small_tilt=0.8, volume=1.5),
    "ETMM": dict(base=0.39, cheap=0.27, coverage=0.90, small_tilt=0.3, volume=1.7),
    "SOHO": dict(base=0.47, cheap=0.15, coverage=0.60, small_tilt=0.9, volume=0.5),
    "JSJX": dict(base=0.60, cheap=0.10, coverage=0.30, small_tilt=-0.5, volume=0.3),
}
N_SYMBOLS = 300


def make_symbols():
    syms = [f"S{i:03d}" for i in range(N_SYMBOLS)]
    mid = np.exp(RNG.normal(np.log(40), 1.1, N_SYMBOLS)).clip(0.5, 2500)
    sp500 = RNG.random(N_SYMBOLS) < np.clip((np.log(mid) - 1) / 6, 0.05, 0.9)
    return pd.DataFrame({"symbol": syms, "mid": mid, "sp500": sp500})


def detailed_rows(firm: str, month: int, syms: pd.DataFrame) -> pd.DataFrame:
    t = FIRMS[firm]
    out = []
    for _, s in syms.iterrows():
        if RNG.random() > t["coverage"]:
            continue
        mid = s["mid"] * (1 + 0.03 * (month - 202608))
        quoted = max(0.01, mid * RNG.uniform(2, 12) / 1e4)
        cheap = quoted / mid * 1e4 > 25   # tick-constrained names
        for otype in ["MXXNN", "LYNNN", "LYNYN"]:
            for size in SIZES:
                lo, hi = SIZE_RANGE[size]
                weight = np.exp(-t["small_tilt"] * SIZES.index(size) / 3) * (3 if otype == "MXXNN" else 1)
                n = int(RNG.poisson(t["volume"] * 40 * weight * (1.5 if s["sp500"] else 0.6)))
                if n == 0:
                    continue
                notional_per = RNG.uniform(lo, hi)
                shares_per = notional_per / mid
                lot = "FRACT" if shares_per < 1 else ("ODD" if shares_per < 100 else "ROUND")
                covered_shares = n * shares_per
                exec_sh = covered_shares * RNG.uniform(0.97, 1.0)
                cancelled = covered_shares - exec_sh if otype != "MXXNN" else 0.0
                eq = t["base"] + (t["cheap"] if cheap else 0) + 0.04 * SIZES.index(size) + RNG.normal(0, 0.06)
                eq = float(np.clip(eq, -0.2, 1.4))
                eff = eq * quoted
                pct_pi = float(np.clip(0.95 - 0.5 * max(eq - 0.5, 0) + RNG.normal(0, 0.02), 0.2, 0.999))
                out_q = exec_sh * (0.01 if eq > 1 else 0.002)
                pi_sh = (exec_sh - out_q) * pct_pi
                at_q = exec_sh - pi_sh - out_q
                pi_amt = max(1e-6, (quoted - eff) / 2 / max(pct_pi, 1e-3))
                speed = exec_sh * RNG.dirichlet([2, 5, 6, 3, 1, 0.3, 0.2, 0.1])
                rs1s, rs1m = eff * 0.55, eff * 0.35
                row = {
                    "dsgnt_participant": "T", "reporter_id": firm, "rpt_month": month, "symbol": s["symbol"],
                    "lot_flag": lot, "size_bucket": size, "order_type": otype,
                    "n_orders": n, "covered_notional": n * notional_per, "covered_shares": covered_shares,
                    "cancelled_shares": cancelled, "exec_shares_here": exec_sh, "exec_shares_away": 0.0,
                    "exec_lt_100us": speed[0], "exec_100us_1ms": speed[1], "exec_1ms_10ms": speed[2],
                    "exec_10ms_1s": speed[3], "exec_1s_10s": speed[4], "exec_10s_30s": speed[5],
                    "exec_30s_5m": speed[6], "exec_5m_plus": speed[7],
                    "rs_50ms": eff * 0.8, "rs_pct_50ms": eff * 0.8 / mid * 100,
                    "rs_1s": rs1s, "rs_pct_1s": rs1s / mid * 100,
                    "rs_15s": eff * 0.45, "rs_pct_15s": eff * 0.45 / mid * 100,
                    "rs_1m": rs1m, "rs_pct_1m": rs1m / mid * 100,
                    "rs_5m": eff * 0.3, "rs_pct_5m": eff * 0.3 / mid * 100,
                    "avg_midpoint": mid, "avg_quoted_spread": quoted, "avg_eff_spread": eff,
                    "avg_eff_spread_pct": eff / mid * 100, "eq_pct": eq * 100,
                    "pi_shares": pi_sh, "pi_amt_per_share": pi_amt, "pi_avg_time_ms": RNG.uniform(1, 30),
                    "at_quote_shares": at_q, "at_quote_avg_time_ms": RNG.uniform(1, 30),
                    "out_quote_shares": out_q, "out_quote_amt_per_share": quoted * 0.2,
                    "out_quote_avg_time_ms": RNG.uniform(1, 60),
                    "pi_bdp_shares": None, "pi_bdp_amt_per_share": None, "at_bdp_shares": None,
                    "out_bdp_shares": None, "out_bdp_amt_per_share": None,
                    "size_benchmark_shares": exec_sh * 0.9, "size_improved_excess_shares": exec_sh * 0.05,
                    "n_filled_orders": n, "reg_exec_shares": exec_sh * 0.99,
                    "reg_exec_shares_on_exchange": exec_sh * 0.2, "filled_avg_time_ms": RNG.uniform(1, 30),
                }
                out.append(row)
    df = pd.DataFrame(out)
    if firm == "SOHO":   # writes "percentage" fields as fractions
        for c in ["eq_pct", "avg_eff_spread_pct", "rs_pct_50ms", "rs_pct_1s", "rs_pct_15s", "rs_pct_1m", "rs_pct_5m"]:
            df[c] = df[c] / 100
    return df


def summary_rows(df: pd.DataFrame, syms: pd.DataFrame, avg_of_ratios: bool) -> pd.DataFrame:
    d = df[df["order_type"].isin(["MXXNN", "LYNNN"])].merge(syms[["symbol", "sp500"]], on="symbol")
    d["w"] = d["pi_shares"] + d["at_quote_shares"] + d["out_quote_shares"]
    d["eq"] = d["avg_eff_spread"] / d["avg_quoted_spread"]
    parts = [d.assign(sz=d["size_bucket"]), d.assign(sz=199999)]
    d2 = pd.concat(parts)
    rows = []
    for (flag, ot, sz), g in d2.groupby(["sp500", "order_type", "sz"]):
        w = g["w"]
        eq = (np.average(g["eq"], weights=w) if avg_of_ratios
              else (w * g["avg_eff_spread"]).sum() / (w * g["avg_quoted_spread"]).sum())
        rows.append({
            "dsgnt_participant": "T", "reporter_id": g["reporter_id"].iloc[0], "rpt_month": g["rpt_month"].iloc[0],
            "sp500_flag": "Y" if flag else "N", "order_type": ot, "size_bucket": sz,
            "avg_order_shares": g["covered_shares"].sum() / g["n_orders"].sum(),
            "avg_order_notional": g["covered_notional"].sum() / g["n_orders"].sum(),
            "avg_midpoint": np.average(g["avg_midpoint"], weights=w),
            "pct_at_quote_or_better": 100 * (g["pi_shares"] + g["at_quote_shares"]).sum() / w.sum(),
            "pct_price_improved": 100 * g["pi_shares"].sum() / w.sum(),
            "avg_pct_price_improvement": 100 * np.average(g["pi_amt_per_share"] / g["avg_midpoint"], weights=w),
            "avg_eff_spread_pct": 100 * np.average(g["avg_eff_spread"] / g["avg_midpoint"], weights=w),
            "avg_quoted_spread_pct": 100 * np.average(g["avg_quoted_spread"] / g["avg_midpoint"], weights=w),
            "eq_pct": 100 * eq,
            "rs_pct_15s": 100 * np.average(g["rs_15s"] / g["avg_midpoint"], weights=w),
            "rs_pct_1m": 100 * np.average(g["rs_1m"] / g["avg_midpoint"], weights=w),
            "avg_exec_time_ms": 12.3,
        })
    return pd.DataFrame(rows)


def fmt(v) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return ""
    if isinstance(v, (float, np.floating)):
        return f"{v:.6f}".rstrip("0").rstrip(".")
    return str(v)


def to_pipe(df: pd.DataFrame, header: bool, crlf: bool, trailing_pipe: bool) -> str:
    cols = [c for _, c, _ in DETAILED_COLUMNS]
    nl = "\r\n" if crlf else "\n"
    lines = []
    if header:
        lines.append("|".join(h for h, _, _ in DETAILED_COLUMNS))
    for rec in df[cols].itertuples(index=False):
        line = "|".join(fmt(v) for v in rec)
        lines.append(line + ("|" if trailing_pipe else ""))
    return nl.join(lines) + nl


def main(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    syms = make_symbols()
    pd.DataFrame({"symbol": syms.loc[syms["sp500"], "symbol"]}).to_csv(out_dir / "sp500_members_synthetic.csv", index=False)
    for month in MONTHS:
        for firm in FIRMS:
            df = detailed_rows(firm, month, syms)
            if firm == "CDRG":
                df.loc[df.index[5], "avg_quoted_spread"] = -0.01
            if firm == "ETMM":
                df = pd.concat([df, df.iloc[[10]]], ignore_index=True)
            text = to_pipe(df, header=firm in ("HRTF", "JNST", "JSJX"), crlf=firm == "CDRG",
                           trailing_pipe=firm == "NITE")
            if firm == "JNST":
                lines = text.split("\n")
                parts = lines[20].split("|")
                lines[20] = "|".join(parts[:30] + parts[31:])     # drop one field
                text = "\n".join(lines)
            if firm == "SOHO":
                lines = text.split("\n")
                parts = lines[7].split("|")
                parts[33] = "N/A"
                lines[7] = "|".join(parts)
                text = "\n".join(lines)

            if firm == "SOHO":
                (out_dir / f"SOHO{month}.txt").write_text(text)
            else:
                zname = {"CDRG": f"TCDRG{month}.zip", "JNST": f"{month}JNST.zip"}.get(firm, f"{firm}{month}.zip")
                with zipfile.ZipFile(out_dir / zname, "w", zipfile.ZIP_DEFLATED) as zf:
                    zf.writestr(f"{firm}{month}.txt", text)

            if firm != "JSJX":
                summ = summary_rows(df.drop_duplicates(), syms, avg_of_ratios=(firm == "NITE"))
                cols = [c for _, c, _ in SUMMARY_COLUMNS]
                buf = io.StringIO()
                buf.write(",".join(h for h, _, _ in SUMMARY_COLUMNS) + "\r\n")
                for rec in summ[cols].itertuples(index=False):
                    buf.write(",".join(fmt(v) for v in rec) + "\r\n")
                (out_dir / f"{firm}{month}.csv").write_text(buf.getvalue())
    (out_dir / "HRTF202608.pdf").write_bytes(b"%PDF-1.4 fake summary rendering\n")
    legacy = "\n".join("|".join(["T", "JNST", "202607", f"S{i:03d}", "11", "21"] + ["100"] * 20) for i in range(5))
    (out_dir / "202607_JNST.txt").write_text(legacy + "\n")
    print(f"synthetic files written to {out_dir}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "synthetic_incoming")
