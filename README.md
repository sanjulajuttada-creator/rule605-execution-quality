# Who gives retail traders the best price? Ranking market makers with SEC Rule 605 data, like-for-like standardization and cluster bootstrap

When you place a stock order through a retail broker, it usually isn't sent to an exchange. Instead, it is routed to a wholesale market maker such as Citadel Securities, Virtu or Jane Street, which fills the order itself. Under the SEC's Rule 605, these firms publish monthly, stock-by-stock reports on the prices they give those orders, and since August 2026 the reports have used an amended format with much richer detail.

In this project, I used 3.5 million rows of Rule 605 data from August and September 2026 to rank the six largest retail wholesalers (Citadel Securities, Virtu, Hudson River Trading, Jane Street, Susquehanna and Two Sigma) on execution quality. I also tested how much the ranking depends on how you measure it: counting every share equally, every dollar equally, or every order equally.

I built the pipeline in Python, pandas, NumPy and SQL (DuckDB), including: (i) parsers that check every row against the SEC's file layout and keep rejected rows with a reason instead of dropping them, (ii) 17 automated data-quality checks, (iii) a like-for-like comparison that scores every firm on the same set of orders with the same market weights, (iv) a cluster bootstrap over stocks to put confidence intervals on each firm's rank, and (v) a reconciliation that rebuilds each firm's published summary report from its own detailed data.

**The short answer: the winner depends on the lens.** On each firm's own customers, Susquehanna (SIG) gives the best prices under every measure. But part of SIG's lead comes from the orders it receives. Once every firm is scored on the same orders, Hudson River Trading ranks first by orders in 100% of bootstrap resamples, while Citadel and SIG are statistically tied by dollars, and Citadel's dollar result rests on an unusual pattern in its large S&P 500 market orders.

| Lens | Raw (each firm's own customers) | Like for like (same orders, same weights) |
|---|---|---|
| By shares | SIG | HRT in August; HRT, Two Sigma and SIG tied in September |
| By dollars | SIG | Citadel and SIG tied |
| By orders | SIG | HRT, in 100% of resamples |

---

## Key findings

E/Q is the effective spread divided by the quoted spread. An E/Q of 0 means the order was filled at the midpoint, 1 means it was filled at the quote, and lower is better.

1. **SIG gives the best raw prices under every lens, in both months.** Its E/Q is 0.198 / 0.199 by dollars, 0.177 / 0.172 by orders and 0.473 / 0.487 by shares (August / September). Jane Street is last or second to last throughout. One caveat: SIG's raw lead by orders depends on fractional-share orders, which SIG and Jane Street don't report. Excluding them for every firm, HRT leads in August (0.158 vs 0.177) and the two are tied in September (0.173 vs 0.172).

2. **Part of SIG's lead is order mix.** Stocks under $5 have the worst E/Q at every firm, and only 33% of SIG's shares and 7% of its orders are in them, versus 43–62% and 12–26% at the other firms. Scored like for like, HRT is #1 by orders in 100% of bootstrap draws, with SIG #2 and Citadel #3.

3. **Citadel's dollar result rests on one anomaly.** On S&P 500 market orders of $20k–$200k, Citadel reports a *negative* effective spread (−0.36 bps in August, −0.57 bps in September), while every other firm reports +0.76 to +1.80 bps. Across all of Citadel's retail dollars, 23–29% carry a negative effective spread, versus 2.5% or less at every other firm. The pattern is absent from Citadel's marketable limit orders, and no other firm shows it.

4. **The like-for-like ranking is robust, except for dollars.** Across 4 robustness scenarios × 2 months, HRT is #1 by shares in all 8 and #1 by orders in 7 of 8 (the 8th is a near tie with SIG). By dollars, the winner depends on Citadel's S&P 500 market orders: excluding them, SIG is #1 in both months, HRT #2, and Citadel falls to #4–5.

5. **Price tier matters.** HRT and SIG lead between $5 and $200. Citadel leads above $200 (the anomaly above) and is last or second to last below $50.

6. **SIG's orders move the market least after the trade.** Its price impact (effective minus 1-minute realized spread) is the lowest under every lens in both months: 1.46 / 1.33 bps by dollars, versus 1.88–2.94 at the other firms. This is consistent with SIG receiving less-informed, easier-to-fill flow, but doesn't prove it.

7. **Scale is not quality.** Citadel delivers the most total price improvement ($215M in August, $190M in September) because it handles the most volume (35–46% of retail dollars in scope). Like for like, outside the anomaly, its E/Q ranks 3rd to 6th.

---

## Data

Rule 605 reports are published monthly by every market maker. From August 2026 they use an amended format, which adds E/Q, the quoted spread, the notional value and the midpoint to every row. Each firm publishes two files a month: a detailed report (pipe-delimited, 55 columns, one row per stock × order type × size bucket × lot type) and a short summary report (CSV, 18 columns).

I limited the analysis to what retail investors actually send: market and marketable limit orders under $200,000, from each firm's wholesale market-making business (single-dealer platforms, which carry mostly institutional flow, are excluded). The analysis uses 22 files: August and September for every firm, except Virtu, whose August files weren't available.

| Firm | Reporter IDs used | Report page |
|---|---|---|
| Citadel Securities | CDRG | https://www.citadelsecurities.com/rule-605-606-statements |
| Virtu | NITE, VIRT | https://www.virtu.com/about/transparency/rule-605-and-606-reporting/ |
| Hudson River Trading | HRTF | https://www.hudsonrivertrading.com/rule605/ |
| Jane Street | JNST | https://www.janestreet.com/execution-quality-reports/ |
| Susquehanna | ETMM | https://sig.com/disclosures/g1x-sec-rule-605-reports/ |
| Two Sigma | SOHW | https://public.s3.com/rule605/soho/ |

`config/sp500_members.csv` lists S&P 500 symbols and turns on the S&P 500 split used in the summary reconciliation.

---

## Method

**Three lenses.** I computed every metric three ways: weighted by shares, by dollars (shares × midpoint price) and by orders. Each lens answers a different question. Shares and dollars ask how the typical share or dollar was treated, so they are dominated by large orders. Orders asks how the typical customer was treated.

**Like-for-like comparison.** Raw rankings are unfair if one firm happens to receive easier orders. To fix this, I split the data into cells (month × stock × order type × size bucket × lot type), kept only the cells that every firm traded, and scored each firm on those cells using the same market-wide weights. I then decomposed each firm's raw-vs-fair gap into a *coverage effect* (trading stocks and sizes other firms don't) and a *mix effect* (the same cells, weighted differently).

**Cluster bootstrap.** To test whether a ranking is real or luck, I resampled stocks with replacement 2,000 times and recomputed every firm's like-for-like E/Q and rank. I resampled whole stocks rather than rows because all rows for one stock are correlated, so resampling rows would make the intervals too narrow. A firm is "better" than another only if it wins in at least 97.5% of resamples; otherwise the pair is a statistical tie.

**Robustness.** I re-ranked the firms under 9 raw scenarios and 4 like-for-like scenarios, each removing one plausible distortion: large market orders, the top-10 stocks, stocks under $5, fractional-share orders, all S&P 500 market orders, and extreme E/Q values (clipped, and compared with weighted medians). One scenario also swaps in the firms' own E/Q formula.

**Data quality.** The pipeline (i) identifies each file's firm and month from its contents rather than its name, (ii) detects each firm's units automatically (one firm could write E/Q as 45.2, another as 0.452), (iii) runs 17 checks with ERROR, WARN and INFO severities, and (iv) rebuilds each firm's published summary report from its detailed report.

That reconciliation showed how the firms compute their own numbers. Summary E/Q is the average effective spread divided by the average quoted spread (matching within 0.1–0.4 percentage points for every firm), not an average of row-level ratios (off by 11–48%). It also showed that real files differ from the SEC's draft specification in three ways: summary columns are in a different order, order types are written `M` / `ML`, and percentages are stored as fractions. The pipeline handles all three.

---

## Verification

- **Reconciliation:** every firm's published summary is rebuilt from its own detailed report, with E/Q within 0.1–0.4 percentage points, % price-improved and % at-or-better within 0.01–0.08 pp, and % spreads within about 2%.
- **Independent recomputation:** a separate implementation, written from scratch from the raw files using only the metric definitions, reproduced the core row counts, headline E/Q, like-for-like results, price-tier results and the Citadel figures to floating-point precision (max difference 1e-14).
- **Reproducibility:** I reran the full pipeline on a second machine (macOS, Python 3.14, pandas 3.1, DuckDB 2.0) from inputs with identical checksums. All 48 bootstrap rows and all 33 weighted-median rows matched to 4 decimals; the bootstrap uses a fixed seed (605).
- **Testing:** `tests/make_synthetic.py` generates fake Rule 605 files with planted problems (a duplicate row, a negative spread, a missing field, a firm that reports fractions, a firm that computes its summary differently). Each problem is caught exactly where it should be, and nowhere else.
- **Data:** 22 input files, 3,545,167 detailed rows, 0 rejected rows and 0 unreadable cells. Two ERROR checks fire, both understood: 6 Jane Street rows report more cancelled plus executed shares than were submitted (3 of them in scope, too few to matter), and Virtu's August is missing.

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

---

## Limitations

- **Two months only,** and Virtu has September only.
- **The reports are self-reported and unaudited.** Buys and sells are combined, and individual orders aren't visible.
- **The like-for-like comparison controls for stock × order type × size × lot,** but not for differences in broker mix within a cell.
- **The shares lens is sensitive to outliers.** Sub-$1 stocks quoted in sub-pennies produce extreme E/Q values; one Citadel row (AMZE, 700,000 shares, E/Q 299) moves its raw September share-weighted E/Q by 0.009. The top of the ranking holds under clipping and medians, but I lead with the orders and dollars lenses.
- **Fractional-share orders** are reported by Citadel, Virtu, HRT and Two Sigma, but not by Jane Street or SIG, so the like-for-like comparison has no fractional cells.
- **Citadel's two detailed files were rebuilt from pasted text** rather than the original downloads. The originals should be downloaded and their checksums compared before publishing.
- **The S&P 500 list is today's constituents,** used as an approximation for August–September 2026. The reconciliation suggests it is close enough (average order size in dollars matches within about 0.1%).
- **Possible methodology differences between firms** (see finding 3) can't be resolved from public data.

---

## Run it

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py all
```

Put the downloaded files, unrenamed, in `data/incoming/` first. `run.py all` runs four steps, which can also be run one at a time: `organize` (copies raw files untouched and records a checksum for each), `parse` (typed Parquet, plus logs of any rejected rows or cells), `build` (DuckDB, the 8 SQL files, the validation report and CSV exports for Tableau) and `analyze` (the bootstrap). For Tableau, use `output/tableau/agg_cells.csv`: its columns are additive, so every metric is a calculated field like `SUM([w_eq]) / SUM([w])`.

To test the pipeline on fake data, run `python tests/make_synthetic.py data/synthetic_incoming` in a separate copy of the repo (the test swaps in a fake S&P 500 list).

```
config/          firm list (reporter ID -> firm) and S&P 500 symbols
src/rule605/     file layouts from the SEC spec, organizer, parsers, DuckDB build
sql/01-02        data model and validation checks
sql/03-04        rankings under each lens, like-for-like comparison
sql/05-08        summary reconciliation and robustness checks
analysis/        cluster bootstrap
tests/           fake data generator with planted problems
run.py           runs the whole pipeline
```

---

## Next steps

- Add October 2026, and the 12 old-format months (August 2025 to July 2026) as a stability check, comparing rankings within each format rather than levels across the switch.
- Add a like-for-like version of price impact, to check whether SIG's lower impact is just its stock mix.
- Build a Tableau dashboard and write a two-page memo: the answer in one sentence and one chart, how it could be wrong, and the surprise.