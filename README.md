# Who gives retail traders the best price?

**Status: work in progress**

## Question
When you place a stock order in a retail brokerage app, it is usually filled by a wholesaler. This project compares six of them: Citadel Securities, Virtu, Hudson River Trading, Jane Street, Susquehanna (SIG) and Two Sigma. It asks:

- Which firm gives retail orders the best prices?
- Does the ranking change depending on how you measure it: by shares, by dollars, or by orders?

## Data
- **Source:** SEC Rule 605 monthly execution-quality reports, which every market center must publish.
- **Months:** August-October 2026, the first months of the amended report format.
- **Size:** about 3.5 million detailed rows across the six firms.

## Tools
Python (pandas, NumPy), SQL (DuckDB), Tableau.

## Main metric
**E/Q** = effective spread / quoted spread.
- 0 = filled at the midpoint (the best realistic price).
- 1 = filled at the quoted price.
- Lower is better.

## Plan
1. Download and organize the raw reports.
2. Parse and clean them, and validate the data.
3. Compare firms three ways: by shares, by dollars and by orders.
4. Compare like for like (same stocks, same weights).
5. Run robustness checks.
6. Build a Tableau dashboard and write a short memo.
