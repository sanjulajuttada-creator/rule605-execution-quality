# Who gives retail traders the best price?

**Question.** Among the six largest US retail wholesalers (Citadel Securities, Virtu, Hudson River Trading, Jane Street, Susquehanna and Two Sigma), who gave retail orders the best prices in August and September 2026 (October to be added once it's posted)? And how much does the ranking depend on whether you count every share equally, every dollar equally, or every order equally, and on the mix of orders each firm happens to receive?

**Data.** SEC Rule 605 monthly execution-quality reports. Every firm must publish them, and from August 2026 they use the amended format, which adds E/Q, the quoted spread, the notional value and the midpoint to each row.

---

## Scope decisions (and why)

| Decision | Choice | Reason |
|---|---|---|
| Months | 2026-08, 2026-09 (2026-10 next) | The first months of the amended format. Dollar weighting can be done from the files themselves, with no outside prices. |
| Firms | CDRG, NITE + VIRT, HRTF, JNST, ETMM, SOHW | The six biggest retail wholesalers. |
| Excluded | HRTS, JSJX, SOHS, Citadel's single-dealer system, Virtu NITQ/KCGM/ITGP | Single-dealer platforms: mostly institutional flow, and now reported separately. |
| Order types | Market (`MXXNN`), marketable limit (`LYNNN`) | What retail investors send. Also the only types in the official summary report. |
| Size | Under $200,000 notional | Matches the summary report's "all sizes" bucket. |
| Headline metric | E/Q = effective spread / quoted spread | Normalized by each stock's own spread, so a $5 stock and a $500 stock are comparable. 0 = midpoint, 1 = at the quote. Lower is better. |
| Supporting metrics | Net price improvement (bps), % price-improved, % at the quote or better, effective spread (bps), realized spread at 1s and 1m, price impact | |
| Weighting lenses | shares, dollars, orders | The core of the story. |

Total dollars of price improvement is exported too, but it measures **size, not quality**. The biggest firm always wins it.

---

## Download checklist

Download these 24 files (August and September 2026; add October once it's posted) and drop them, unrenamed, into `data/incoming/`. Virtu's August files weren't available for this run, so the results below use 22. Zip/txt = detailed report, csv = summary report. PDFs are optional.

| Firm | Page | Download | Skip |
|---|---|---|---|
| Citadel Securities | https://www.citadelsecurities.com/rule-605-606-statements | "OTC Market Maker" column: 605a1 (txt) + 605a2 (csv), Aug + Sep | "Single Dealer Trading System" column |
| Virtu | https://www.virtu.com/about/transparency/rule-605-and-606-reporting/ | NITE and VIRT zips, Aug + Sep (each zip holds both the detailed and the summary report) | NITQ (optional), KCGM, ITGP |
| Hudson River Trading | https://www.hudsonrivertrading.com/rule605/ | HRTF202608/09 .zip + .csv | HRTS |
| Jane Street | https://www.janestreet.com/execution-quality-reports/ | JNST202608/09 .zip + .csv | JSJX |
| Susquehanna | https://sig.com/disclosures/g1x-sec-rule-605-reports/ | Aug + Sep detailed + summary | single-dealer files, if any |
| Two Sigma | https://public.s3.com/rule605/soho/ | SOHW202608/09 .zip + .csv | SOHS, TSOHO (old format) |

`config/sp500_members.csv` (included) lists S&P 500 symbols in a single column called `symbol`. It turns on the S&P 500 split and the summary-report reconciliation. Ideally it reflects membership as of the first of each month; see Limitations.

---

## Run it

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py all            # organize -> parse -> build -> analyze
```

Or one step at a time: `python run.py organize | parse | build | analyze`.

| Step | What it does | Output |
|---|---|---|
| organize | Copies downloads into `data/raw/{reporter}/{yyyymm}/` untouched. Reads the reporter ID and month from the file *contents*, and records a SHA-256 hash plus layout type for each file. | `data/raw/manifest.csv` |
| parse | Detailed files (pipe-delimited, 55 columns) and summary files (CSV, 18 columns) become typed Parquet. Bad rows and bad cells are kept, with reasons, in separate files instead of being dropped silently. | `data/clean/`, `data/rejects/` |
| build | Loads everything into DuckDB, detects units per firm, runs `sql/01-08`, prints the validation results, and exports CSVs for Tableau. | `output/rule605.duckdb`, `output/tableau/*.csv` |
| analyze | Cluster bootstrap over stocks for confidence intervals on E/Q and rank, pairwise head-to-head results, and weighted medians. | `output/analysis/*.csv` |

### Folder map
```
config/firms.csv           reporter id -> firm, include flag, report page
src/rule605/spec.py        column layouts and code lists, from the SEC specs
src/rule605/organize_raw.py, parse.py, build_db.py
sql/01_model.sql           fact table + `core` retail view (dedupe, weights, unit-normalized metrics)
sql/02_validation.sql      data-quality checks
sql/03_metrics.sql         rankings under each weighting lens, additive tables for Tableau
sql/04_standardized.sql    like-for-like comparison and mix decomposition
sql/05_reconcile_summary.sql  rebuild each firm's summary from its detailed file
sql/06_sensitivity.sql     re-rank under 9 scenarios (robustness)
sql/07_standardized_by_tier.sql  like-for-like within price tiers + each firm's tier mix
sql/08_standardized_sensitivity.sql  robustness of the like-for-like ranking
analysis/bootstrap_ranks.py
tests/make_synthetic.py    FAKE data generator for testing (never analyze it)
```

---

## Validation checks (`validation_results`)

| Check | Severity | What it catches |
|---|---|---|
| V01a / V01b | WARN / ERROR | Repeated keys. Exact copies are dropped; conflicting copies are an error. |
| V02 | ERROR | Order type, size, lot or reporter codes that aren't in the spec. |
| V03 | WARN | A month before the amended format started (August 2026). |
| V04 | ERROR | Cancelled plus executed shares greater than the shares submitted. |
| V05 / V06 | INFO | Whether price-improved + at-quote + outside-quote shares equal shares executed here, or here + away. This tells you which base the price stats use. |
| V07 | WARN | Speed buckets that don't sum to executed shares. |
| V08 | ERROR | Negative values where negatives are impossible. |
| V09 / V10 | WARN | Executions with missing price stats, or a zero quoted spread (E/Q undefined). |
| V11 | WARN | Reported E/Q that disagrees with effective / quoted computed from the dollar columns. |
| V12 | WARN | Extreme E/Q values. |
| V13 / V14 | WARN | Average notional outside its size bucket; "fractional" rows that average a share or more per order. |
| V15 | INFO | Best-available-displayed-price columns. These are expected to be blank for now. |
| V16 / V17 | ERROR | A firm-month missing; a reporter ID not mapped in `firms.csv`. |

**Unit detection (`unit_detection`).** The spec calls some fields "percentage", but a firm could write 45.2, 0.452 or bps. Each firm's reported E/Q and percentage effective spread are compared with the same values rebuilt from the dollar columns, and the unit is picked per firm.

---

## How the comparison works

1. **Raw rankings** (`firm_month_metrics`, `rank_flip`): E/Q under each lens. Two ways of combining rows are reported:
   - `eq_avg`: the weighted average of row E/Qs.
   - `eq_ratio_of_avgs`: average effective spread divided by average quoted spread.
2. **Like-for-like comparison** (`standardized_metrics`):
   - A *cell* is one month × stock × order type × size bucket × lot flag.
   - Only cells where all six firms traded are kept, and every firm is scored with the same market weights.
   - `coverage_effect` = raw E/Q on all cells − raw E/Q on common cells. This measures stocks and sizes only some firms trade.
   - `mix_effect` = raw E/Q on common cells − standardized E/Q. This measures the same cells with a different volume mix.
   - `share_of_volume_in_common_cells` tells you how representative the like-for-like comparison is.
3. **Uncertainty** (`output/analysis`): resample stocks 2,000 times and get 95% intervals for E/Q and rank. `pairwise_head_to_head.csv` labels each pair of firms "better", "worse" or "statistical tie".
4. **Reconciliation** (`summary_reconciliation_scorecard`): each firm's published summary is rebuilt from its detailed file. The `eq_pct` rows show whether the firm computes E/Q as a ratio of averages or as an average of ratios.

### Tableau
Use `output/tableau/agg_cells.csv`. It contains **additive** columns (`w`, `w_eq`, `w_eff_bps`, ...), so every metric is a calculated field like `SUM([w_eq]) / SUM([w])`. Filter on `lens`. Never average the averages. Tableau Public reads files, not databases, which is why everything is exported to CSV.

---

## What the real files look like (confirmed on Aug-Sep 2026 data)

- **Detailed reports** match Exhibit A exactly: a header row, 55 pipe-delimited columns and CRLF line endings. Across 3.5M rows, no row was rejected and no numeric cell was unreadable.
- **"Pct" fields are fractions,** not percents. For example, E/Q comes as 0.589, and the percentage effective spread as 0.000976 (9.76 bps). `unit_detection` picks this up per firm.
- **Price statistics cover all executed shares:** price-improved + at-quote + outside-quote shares equal shares executed here plus away. (V06 fails on 7 of 1.7M rows.)
- **Summary % spreads are average spread / average midpoint** (rebuilt within about 2%).
- **Two ERROR checks fire, both understood.** V04 flags 6 Jane Street rows where cancelled plus executed shares exceed shares submitted (3 of them in the comparison set, too few to matter). V16 flags Virtu's missing August.
- **Summary reports differ from the SEC draft spec** in three ways:
  - OrderSize comes *before* OrderType.
  - Order types are `M` / `ML`, not `MXXNN` / `LYNNN`.
  - Percentages are fractions.
  The pipeline normalizes all three (`summary_norm`).
- **Firms compute summary E/Q as average effective spread ÷ average quoted spread.** Rebuilding it from the detailed files matches within about 0.1 to 0.4 percentage points for every firm. An average of row-level ratios is off by 11-48%.
- **Two Sigma** uses SOHW (wholesale) and SOHS from August 2026, not SOHO.
- **Virtu:** VIRT has no rows in the retail comparison set (market and marketable limit orders under $200k), so there's no double counting with NITE.
- **S&P 500 list:** `config/sp500_members.csv` is the current constituents list from github.com/datasets/s-and-p-500-companies. It approximates membership "as of the first of the month". The summary reconciliation suggests it is close enough: average order size in dollars, which depends on the S&P 500 split, matches within about 0.1%.

## Findings (August-September 2026; Virtu has September only)

E/Q = effective spread / quoted spread. 0 = filled at the midpoint, 1 = at the quote, lower = better.

1. **Raw results (each firm's own customers): SIG gave the best prices under every lens, in both months.**
   - By dollars: E/Q 0.198 / 0.199.
   - By orders: 0.177 / 0.172.
   - By shares: 0.473 / 0.487.
   Jane Street is last or second-to-last throughout (`firm_month_metrics`).
   *Caveat:* SIG's raw by-orders lead depends on fractional-share orders. SIG and Jane Street report none, while HRT's (E/Q about 0.89) pull its average down. Excluding fractional shares for everyone (`sensitivity`, scenario h):
   - August: HRT 0.158 vs SIG 0.177.
   - September: HRT 0.173 vs SIG 0.172 (a tie).
2. **Part of SIG's lead is order mix.** Only 33% of SIG's shares and 7% of its orders are in stocks under $5, versus 43-62% and 12-26% at the other firms (`tier_mix`). Sub-$5 stocks have the worst E/Q everywhere. Scored like for like (same cells, same market weights, `standardized_metrics` + `output/analysis/bootstrap_ranks.csv`):
   - **By orders:** HRT #1 in 100% of bootstrap draws; SIG #2; Citadel #3.
   - **By shares:** HRT #1 in August. In September HRT, Two Sigma and SIG are statistically tied.
   - **By dollars:** Citadel and SIG statistically tied (Citadel #1 in 57.5% of pooled draws); HRT #3.
3. **Citadel's dollar result rests on one anomaly** (23-29% of all of Citadel's retail dollars carry a negative effective spread, vs 2.5% or less at every other firm; it extends to S&P 500 market orders from $5k). On S&P 500 market orders of $20k-$200k, Citadel reports a negative effective spread: -0.36 bps in August and -0.57 bps in September. Every other firm reports +0.76 to +1.80 bps. 61-70% of Citadel's dollars in that cut have a negative effective spread, and its realized spreads there are negative too. The pattern is absent from Citadel's marketable limit orders in the same cut, and no other firm shows it.
4. **Like-for-like robustness** (`standardized_sensitivity`, 4 scenarios × 2 months):
   - **By shares:** HRT is #1 in all 8.
   - **By orders:** HRT is #1 in 7 of 8 (the 8th is a near-tie with SIG). Citadel is #3 in all 8.
   - **By dollars:** the winner depends on Citadel's S&P 500 market orders. Excluding them, SIG is #1 in both months, HRT #2, and Citadel #4-5. Excluding market orders of $20k+, HRT and SIG are the top two.
5. **Within price tiers** (`standardized_by_tier`): HRT and SIG lead between $5 and $200. Citadel leads at $200+ (the anomaly) and is last or second-to-last below $50.
6. **SIG's flow has the lowest post-trade price impact** (effective minus 1-minute realized spread) under every lens in both months (`firm_month_metrics`). By dollars: 1.46 / 1.33 bps, vs 1.88-2.94 at the other firms. This fits it receiving less-informed (easier) flow, but doesn't prove it.
7. **Scale is not quality.** Citadel delivers the most total price improvement ($215M in August, $190M in September) because it has the most volume (35-46% of retail-scope dollars). Its E/Q ranks are 3rd-6th like for like outside the anomaly.

## Verification

- **Independent recomputation.** A separate implementation, written from scratch from the raw files with only the metric definitions (not this code), reproduced six blocks to floating-point precision (max difference 1e-14):
  - core row counts;
  - headline E/Q under all three lenses;
  - like-for-like E/Q and common-cell counts;
  - price-tier results;
  - the Citadel large-market-order figures;
  - the raw MU rows.
  It also found zero duplicate keys, and every in-scope row carried its own reported E/Q and percentage spreads. The checker cross-checked its own Python with a second SQL implementation.
- **Reconciliation.** Every firm's published summary report is rebuilt from its own detailed report (`summary_reconciliation_scorecard`):
  - E/Q within about 0.1-0.4 percentage points;
  - % price-improved and % at-the-quote-or-better within 0.01-0.08 pp;
  - % spreads within about 2%.
- **Reproducibility.** The full pipeline was rerun on a second machine (macOS, Python 3.14, pandas 3.1, DuckDB 2.0) from inputs with identical checksums. All 48 bootstrap rows and all 33 weighted-median rows matched to 4 decimals; the bootstrap uses a fixed seed (605).
- **Inputs.** 22 input files, about 3.5M detailed rows, 0 rejected rows, 0 unreadable cells. The organizer records a SHA-256 checksum for every input in `data/raw/manifest.csv`. The checksums of the 22 files behind these results:

<details><summary>Input checksums (SHA-256)</summary>

```
4019be5002e26f6a2aa164e7357a2a0f3f1e3f12e1bf252c340bbe3a119917e5  CDRG202608.csv
b2856ba27c8308e94e65e11f35e1946bffd5109ef06a689fdd8b0eb0f85a4279  CDRG202608.txt
17dc554771dda8017e9366ddba08b28a0a111be6e25e70a7f080fd7568b0dfba  CDRG202609.csv
c58a998241cefcf05d027b07ed388ee0d4cec88529d797f77964728c4f6bba77  CDRG202609.txt
772f9a5c05b6185dcbb419ae3d475aa4a51c49554cc1cce27f06b432a920ffcb  ETMM202608.csv
83409ace0029454dcef15a07ec1f3b7e6d4708a05fbe075f12bb34a5b06e0fd8  ETMM202608.zip
375315a343c9515aaa12b97e072e02cbcab854d7dcb331a61bef17d561c1d266  ETMM202609.csv
287b8df2c4904a6e57eae299b590ac31046303f4c0c2cf930b4f57cc23407065  ETMM202609.zip
7f07bb7f298622e30f7c98be1689618b6e996291ea5d029ea38bc53cb338443e  HRTF202608.csv
a1594bbde6bfc5994d3322220e5527bf5813f52aeb6b196cc7a2243619c55acc  HRTF202608.zip
7e01ba5b5490c8fe055d243d974a2791f6a95bdc0ced3eccf9c7d25d936a8137  HRTF202609.csv
319586c3a4a233a5e3356ae225e072e8aca1cfcaa8ca8568db75d140f1d89bff  HRTF202609.zip
e33ad87f7bed29d814f5ae8ccf169203ff22ff7c8dccefa79513c5b702f692cd  JNST202608.csv
2238a48ad88529dd9e0037a2f885a2c94211bf6dc39346e12f15ea983035ada0  JNST202608.zip
094d870c7f3df119a03a4f5fa27e7734898a23deb5dbe5d4c1beac379adc08d5  JNST202609.csv
cf5a5d77934b8c957e77f39ec9e5d8a0ad269fb591ea7e7790b74c9c18087826  JNST202609.zip
882692dae2373b0abbf9292be479005d5911301d69be1287a6c02f040126ac98  NITE202609.zip
d779446ae69940c84d8b2de772ffda06bfec66669271d66dd551892c1bd7ebb0  SOHW202608.csv
5e11f125ef9fc4740a6639c02b505c463b2f449331117ca1b54166fd50de516e  SOHW202608.zip
77cd60297ec369e9bfd11cfb83e17fb1cd0856133743484571f8f2f2b3baa519  SOHW202609.csv
993b3a865db72961f8dd71b1bb12f263503ab0377fa45ef673d329167eb67f38  SOHW202609.zip
bdbe2361085fcfd8452f6a237e65ccf6950f902c47ea9bf889e8ea73b6b90d49  VIRT202609.zip
```
</details>

## Limitations
- Two months only. Virtu's August is missing, so its pooled numbers are September-only and August market shares exclude it.
- Reports are self-reported and unaudited. Buys and sells are combined, and individual orders are not visible.
- The like-for-like comparison controls for stock × order type × size × lot. It cannot control for differences in broker mix *within* a cell.
- The S&P 500 list is today's constituents, used as an approximation for August-September 2026. It includes 2 tickers (SKYD, VYLR) that appear in no report, so it is newer than the data.
- **The shares lens is outlier-sensitive.** Sub-$1 stocks quoted in sub-pennies produce extreme E/Q values. For example, one Citadel row (AMZE, 700,000 shares, E/Q 299) moves its raw September share-weighted E/Q by 0.009. Rows with |E/Q| > 2 add +0.07 to +0.28 to raw share-weighted levels. Rankings at the top hold under clipping and medians (scenarios e and i, `weighted_medians.csv`), so lead with the orders and dollars lenses.
- **Fractional-share orders** are reported by Citadel (12% of its orders), Virtu, HRT and Two Sigma, but not by Jane Street or SIG. The like-for-like comparison has no fractional cells as a result.
- **Citadel's two detailed files were rebuilt from pasted text** (LF line endings) rather than the original downloads. Re-download the originals and compare checksums before publishing.
- 93 symbols sit within 0.5% of a price-tier boundary, so tier membership for those names is sensitive to how price is measured.
- Odd-lot price-improvement fields (best available displayed price) are blank by design until the odd-lot data plan is live.
- Possible methodology differences between firms (see finding 3) cannot be resolved from public data.

## Next steps
- Add a like-for-like version of price impact (same common cells and market weights) to check that SIG's lower impact isn't just its stock mix.
- Add the 12 old-format months (August 2025 to July 2026) as a stability check. Compare rankings within each format, not levels across the switch.
- Write the memo: the answer in one sentence and one chart, how this could be wrong, a data lineage table, and the surprise.
