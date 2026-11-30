"""
Step 4 - how sure are we about the ranking?

1. Standardized E/Q per firm on common cells (same market weights for everyone),
   with a cluster bootstrap over symbols: resample stocks with replacement, recompute,
   and record each firm's rank. Gives a 95% interval for E/Q and for the rank itself.
2. Pairwise: share of bootstrap draws where firm A beats firm B.
   Anything between 2.5% and 97.5% is a statistical tie at the 95% level.
3. Weighted medians of row-level E/Q (the statistic trade press often quotes),
   next to weighted means, for each lens.

Usage:  python analysis/bootstrap_ranks.py [--draws 2000] [--seed 605]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[1]


def weighted_quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    order = np.argsort(values)
    v, w = values[order], weights[order]
    cw = np.cumsum(w)
    if cw[-1] <= 0:
        return float("nan")
    return float(np.interp(q * cw[-1], cw - w / 2, v))   # midpoint rule, smooth for ties


def bootstrap_one(num: np.ndarray, den: np.ndarray, firms: list[str], draws: int, rng) -> tuple[pd.DataFrame, pd.DataFrame]:
    """num: S x F matrix of sum(w_market * eq_firm) per symbol; den: S vector of sum(w_market)."""
    S, F = num.shape
    point = num.sum(0) / den.sum()
    counts = rng.multinomial(S, np.full(S, 1.0 / S), size=draws).astype(np.float64)   # draws x S
    est = (counts @ num) / (counts @ den)[:, None]                                       # draws x F
    ranks = est.argsort(axis=1).argsort(axis=1) + 1                                      # 1 = best (lowest E/Q)
    summary = pd.DataFrame({
        "firm": firms,
        "eq_standardized": point,
        "eq_ci_low": np.percentile(est, 2.5, axis=0),
        "eq_ci_high": np.percentile(est, 97.5, axis=0),
        "rank_point": point.argsort().argsort() + 1,
        "rank_ci_low": np.percentile(ranks, 2.5, axis=0),
        "rank_ci_high": np.percentile(ranks, 97.5, axis=0),
        "p_rank_1": (ranks == 1).mean(axis=0),
        "n_symbols": S,
    }).sort_values("eq_standardized")
    pair = pd.DataFrame((est[:, :, None] < est[:, None, :]).mean(axis=0), index=firms, columns=firms)
    pair.index.name = "p_row_beats_column"
    return summary, pair


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--draws", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=605)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    con = duckdb.connect(str(PROJECT / "output" / "rule605.duckdb"), read_only=True)
    cells = con.execute("""
        SELECT f.lens, f.rpt_month, f.firm, f.symbol,
               SUM(m.w_market * f.eq_firm) AS num, SUM(m.w_market) AS den
        FROM common_firm_cells f
        JOIN common_cell_weights m USING (lens, rpt_month, symbol, order_type, size_bucket, lot_flag)
        GROUP BY ALL
    """).df()
    rows = con.execute("SELECT lens, rpt_month, firm, eq, w FROM core_weighted WHERE w > 0").df()
    con.close()

    out_dir = PROJECT / "output" / "analysis"
    out_dir.mkdir(parents=True, exist_ok=True)
    if cells.empty:
        print("[bootstrap] no common cells - need at least one month where every included firm traded the same cells")
        return

    results, pairs = [], []
    for lens in ["shares", "dollars", "orders"]:
        sub = cells[cells["lens"] == lens]
        # Pooling months is only fair for firms present in EVERY month; otherwise a firm
        # with one month of data gets divided by two months of market volume.
        by_month = {m: set(g["firm"]) for m, g in sub.groupby("rpt_month")}
        pooled_firms = set.intersection(*by_month.values())
        dropped = sorted(set.union(*by_month.values()) - pooled_firms)
        if dropped and lens == "shares":
            print(f"[bootstrap] pooled 'ALL' excludes {dropped} (not present in every month); "
                  f"see the per-month rows for them")
        periods = [(str(m), g) for m, g in sub.groupby("rpt_month")]
        if len(by_month) > 1 and len(pooled_firms) >= 2:
            periods = [("ALL", sub[sub["firm"].isin(pooled_firms)])] + periods
        for period, part in periods:
            # cluster = symbol (pooled across months for ALL)
            numw = part.pivot_table(index="symbol", columns="firm", values="num", aggfunc="sum")
            denw = part.groupby(["symbol", "firm"])["den"].sum().unstack()
            numw = numw.dropna()                      # common cells => every firm present
            den = denw.loc[numw.index].iloc[:, 0].to_numpy()
            firms = list(numw.columns)
            summ, pair = bootstrap_one(numw.to_numpy(), den, firms, args.draws, rng)
            summ.insert(0, "period", period)
            summ.insert(0, "lens", lens)
            results.append(summ)
            p = pair.reset_index().melt(id_vars="p_row_beats_column", var_name="opponent", value_name="p_beats")
            p = p.rename(columns={"p_row_beats_column": "firm"})
            p.insert(0, "period", period)
            p.insert(0, "lens", lens)
            pairs.append(p[p["firm"] != p["opponent"]])

    res = pd.concat(results, ignore_index=True)
    prs = pd.concat(pairs, ignore_index=True)
    prs["verdict"] = np.select([prs["p_beats"] >= 0.975, prs["p_beats"] <= 0.025],
                               ["better", "worse"], "statistical tie")

    med = []
    for (lens, month, firm), g in rows.groupby(["lens", "rpt_month", "firm"]):
        med.append({"lens": lens, "rpt_month": month, "firm": firm,
                    "eq_weighted_mean": float(np.average(g["eq"], weights=g["w"])),
                    "eq_weighted_median": weighted_quantile(g["eq"].to_numpy(), g["w"].to_numpy(), 0.5)})
    med = pd.DataFrame(med).sort_values(["lens", "rpt_month", "eq_weighted_median"])

    res.to_csv(out_dir / "bootstrap_ranks.csv", index=False)
    prs.to_csv(out_dir / "pairwise_head_to_head.csv", index=False)
    med.to_csv(out_dir / "weighted_medians.csv", index=False)

    pd.set_option("display.width", 200)
    print(f"[bootstrap] {args.draws} draws, clusters = symbols")
    show = res[["lens", "period", "firm", "eq_standardized", "eq_ci_low", "eq_ci_high",
                "rank_point", "rank_ci_low", "rank_ci_high", "p_rank_1"]]
    print(show.round(4).to_string(index=False))
    print("\n[bootstrap] weighted mean vs median E/Q (raw, all cells)")
    print(med.round(4).to_string(index=False))
    print(f"\n[bootstrap] wrote {out_dir}")


if __name__ == "__main__":
    main()
