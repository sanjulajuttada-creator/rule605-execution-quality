-- =====================================================================
-- 05_reconcile_summary.sql  -  rebuild each firm's published summary report
-- from its own detailed report and compare.
--
-- The summary splits S&P 500 vs other stocks, so this needs config/sp500_members.csv
-- (one column: symbol, membership as of the first day of the month). Without it
-- the table is created empty.
--
-- If the numbers match, you know exactly how firms compute the summary
-- (e.g. whether E/Q is avg-effective / avg-quoted or an average of ratios).
-- If they don't, that gap is a finding.
-- =====================================================================

CREATE OR REPLACE TABLE summary_rebuilt AS
WITH d AS (
    SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket,
           n_orders, covered_shares, covered_notional, w_shares, avg_midpoint,
           pi_shares, at_quote_shares, avg_eff_spread, avg_quoted_spread, eq,
           eff_spread_bps
    FROM fact
    WHERE is_core_retail AND sp500_flag IN ('Y', 'N')
),
by_size AS (
    SELECT * FROM d WHERE size_bucket < 200000
    UNION ALL
    SELECT reporter_id, rpt_month, sp500_flag, order_type, 199999 AS size_bucket,
           n_orders, covered_shares, covered_notional, w_shares, avg_midpoint,
           pi_shares, at_quote_shares, avg_eff_spread, avg_quoted_spread, eq, eff_spread_bps
    FROM d WHERE size_bucket < 200000
    UNION ALL
    SELECT * FROM d WHERE size_bucket = 200000
)
SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket,
       SUM(covered_shares) / NULLIF(SUM(n_orders), 0)                         AS avg_order_shares,
       SUM(covered_notional) / NULLIF(SUM(n_orders), 0)                       AS avg_order_notional,
       SUM(w_shares * avg_midpoint) / NULLIF(SUM(w_shares), 0)                AS avg_midpoint,
       100 * SUM(COALESCE(pi_shares,0) + COALESCE(at_quote_shares,0)) / NULLIF(SUM(w_shares), 0) AS pct_at_quote_or_better,
       100 * SUM(COALESCE(pi_shares,0)) / NULLIF(SUM(w_shares), 0)            AS pct_price_improved,
       SUM(w_shares * eff_spread_bps) / NULLIF(SUM(w_shares), 0) / 100        AS avg_eff_spread_pct,     -- bps -> percent (avg of row %)
       100 * SUM(w_shares * avg_eff_spread) / NULLIF(SUM(w_shares * avg_midpoint), 0)    AS eff_spread_pct_ratio_of_avgs,
       100 * SUM(w_shares * avg_quoted_spread) / NULLIF(SUM(w_shares * avg_midpoint), 0) AS quoted_spread_pct_ratio_of_avgs,
       100 * SUM(w_shares * avg_eff_spread) / NULLIF(SUM(w_shares * avg_quoted_spread), 0) AS eq_pct_ratio_of_avgs,
       100 * SUM(w_shares * eq) / NULLIF(SUM(w_shares), 0)                    AS eq_pct_avg_of_ratios
FROM by_size
GROUP BY ALL;

-- Real summary files differ from the SEC draft spec: order types are written
-- 'M' / 'ML' (not MXXNN / LYNNN), OrderSize comes before OrderType, and the
-- "Pct" fields are fractions. Normalize before comparing.
CREATE OR REPLACE VIEW summary_norm AS
SELECT s.*,
       CASE upper(s.order_type) WHEN 'M' THEN 'MXXNN' WHEN 'ML' THEN 'LYNNN'
                                ELSE upper(s.order_type) END AS order_type_std,
       COALESCE(u.pct_to_percent, 1.0)                     AS pct_to_percent
FROM raw_summary s
LEFT JOIN summary_units u USING (reporter_id);

CREATE OR REPLACE TABLE summary_reconciliation AS
WITH s AS (
    SELECT reporter_id, rpt_month, sp500_flag, order_type_std AS order_type, size_bucket,
           avg_order_shares, avg_order_notional, avg_midpoint,
           pct_at_quote_or_better * pct_to_percent AS pct_at_quote_or_better,
           pct_price_improved     * pct_to_percent AS pct_price_improved,
           avg_eff_spread_pct     * pct_to_percent AS avg_eff_spread_pct,
           avg_quoted_spread_pct  * pct_to_percent AS avg_quoted_spread_pct,
           eq_pct                 * pct_to_percent AS eq_pct
    FROM summary_norm
),
j AS (
    SELECT s.reporter_id, s.rpt_month, s.sp500_flag, s.order_type, s.size_bucket,
           s.avg_order_shares AS pub_avg_order_shares,   r.avg_order_shares,
           s.avg_order_notional AS pub_avg_order_notional, r.avg_order_notional,
           s.avg_midpoint AS pub_avg_midpoint,           r.avg_midpoint,
           s.pct_at_quote_or_better AS pub_pct_at_or_better, r.pct_at_quote_or_better,
           s.pct_price_improved AS pub_pct_pi,           r.pct_price_improved,
           s.avg_eff_spread_pct AS pub_eff_spread_pct,   r.avg_eff_spread_pct, r.eff_spread_pct_ratio_of_avgs,
           s.avg_quoted_spread_pct AS pub_quoted_spread_pct, r.quoted_spread_pct_ratio_of_avgs,
           s.eq_pct AS pub_eq_pct, r.eq_pct_ratio_of_avgs, r.eq_pct_avg_of_ratios
    FROM s JOIN summary_rebuilt r USING (reporter_id, rpt_month, sp500_flag, order_type, size_bucket)
)
SELECT * FROM (
    SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket, 'avg_order_shares' AS metric,
           pub_avg_order_shares AS published, avg_order_shares AS rebuilt FROM j
    UNION ALL SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket, 'avg_order_notional',
           pub_avg_order_notional, avg_order_notional FROM j
    UNION ALL SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket, 'avg_midpoint',
           pub_avg_midpoint, avg_midpoint FROM j
    UNION ALL SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket, 'pct_at_quote_or_better',
           pub_pct_at_or_better, pct_at_quote_or_better FROM j
    UNION ALL SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket, 'pct_price_improved',
           pub_pct_pi, pct_price_improved FROM j
    UNION ALL SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket, 'avg_eff_spread_pct (avg of row %)',
           pub_eff_spread_pct, avg_eff_spread_pct FROM j
    UNION ALL SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket, 'avg_eff_spread_pct (avg eff / avg mid)',
           pub_eff_spread_pct, eff_spread_pct_ratio_of_avgs FROM j
    UNION ALL SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket, 'avg_quoted_spread_pct (avg quoted / avg mid)',
           pub_quoted_spread_pct, quoted_spread_pct_ratio_of_avgs FROM j
    UNION ALL SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket, 'eq_pct (ratio of avgs)',
           pub_eq_pct, eq_pct_ratio_of_avgs FROM j
    UNION ALL SELECT reporter_id, rpt_month, sp500_flag, order_type, size_bucket, 'eq_pct (avg of ratios)',
           pub_eq_pct, eq_pct_avg_of_ratios FROM j
)
WHERE published IS NOT NULL OR rebuilt IS NOT NULL;

-- one line per firm x metric: how close is the rebuild?
CREATE OR REPLACE TABLE summary_reconciliation_scorecard AS
SELECT reporter_id, metric,
       COUNT(*)                                                     AS n_rows,
       median(abs(rebuilt - published))                             AS median_abs_diff,
       median(abs(rebuilt - published) / NULLIF(abs(published), 0)) AS median_rel_diff,
       median(rebuilt / NULLIF(published, 0))                       AS median_ratio_rebuilt_to_published
FROM summary_reconciliation
WHERE published IS NOT NULL AND rebuilt IS NOT NULL
GROUP BY ALL
ORDER BY reporter_id, metric;
