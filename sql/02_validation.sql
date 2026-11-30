-- =====================================================================
-- 02_validation.sql  -  data quality checks
-- Every check returns: check_id, severity, description, n_fail, n_checked, example
--   severity: ERROR  = fix or exclude before analysis
--             WARN   = investigate, mention in write-up
--             INFO   = tells you something about how firms build the files
-- =====================================================================

CREATE OR REPLACE TABLE validation_results AS

-- 1. duplicate natural keys (checked on the raw rows; the model keeps the first one)
SELECT 'V01a_exact_duplicates_removed' AS check_id, 'WARN' AS severity,
       'Identical rows repeated for the same firm/month/symbol/lot/size/order type (extra copies dropped)' AS description,
       COALESCE(SUM(n - 1) FILTER (WHERE n_versions = 1), 0)::BIGINT AS n_fail,
       (SELECT COUNT(*) FROM raw_detailed)::BIGINT AS n_checked,
       ANY_VALUE(k) FILTER (WHERE n_versions = 1) AS example
FROM (SELECT reporter_id || ' ' || rpt_month || ' ' || symbol || ' ' || order_type || ' ' || size_bucket AS k,
             COUNT(*) n,
             COUNT(DISTINCT hash(n_orders, covered_shares, exec_shares_here, avg_eff_spread,
                                 avg_quoted_spread, eq_pct, pi_shares)) AS n_versions
      FROM raw_detailed GROUP BY reporter_id, rpt_month, symbol, lot_flag, size_bucket, order_type
      HAVING COUNT(*) > 1)

UNION ALL
SELECT 'V01b_conflicting_duplicates', 'ERROR',
       'Same key repeated with DIFFERENT values (first one kept - find out which is right)',
       COALESCE(SUM(n - 1) FILTER (WHERE n_versions > 1), 0)::BIGINT,
       (SELECT COUNT(*) FROM raw_detailed)::BIGINT,
       ANY_VALUE(k) FILTER (WHERE n_versions > 1)
FROM (SELECT reporter_id || ' ' || rpt_month || ' ' || symbol || ' ' || order_type || ' ' || size_bucket AS k,
             COUNT(*) n,
             COUNT(DISTINCT hash(n_orders, covered_shares, exec_shares_here, avg_eff_spread,
                                 avg_quoted_spread, eq_pct, pi_shares)) AS n_versions
      FROM raw_detailed GROUP BY reporter_id, rpt_month, symbol, lot_flag, size_bucket, order_type
      HAVING COUNT(*) > 1)

UNION ALL
-- 2. codes not in the spec
SELECT 'V02_unknown_codes', 'ERROR',
       'Order type, size bucket, lot flag or reporter id not in the lookup tables',
       COUNT(*) FILTER (WHERE order_type_label IS NULL OR size_label IS NULL OR lot_label IS NULL OR firm IS NULL),
       COUNT(*),
       ANY_VALUE(reporter_id || ' ' || COALESCE(order_type,'?') || ' ' || COALESCE(size_bucket::VARCHAR,'?') || ' ' || COALESCE(lot_flag,'?'))
         FILTER (WHERE order_type_label IS NULL OR size_label IS NULL OR lot_label IS NULL OR firm IS NULL)
FROM fact

UNION ALL
-- 3. months before the amended format
SELECT 'V03_pre_amendment_month', 'WARN',
       'Rows dated before 202608 in a new-format file',
       COUNT(*) FILTER (WHERE rpt_month < 202608), COUNT(*),
       ANY_VALUE(source_file) FILTER (WHERE rpt_month < 202608)
FROM fact

UNION ALL
-- 4. share accounting: cancelled + executed can't exceed what was submitted
SELECT 'V04_shares_exceed_covered', 'ERROR',
       'Cancelled + executed (here + away) shares exceed covered shares by >0.5%',
       COUNT(*) FILTER (WHERE COALESCE(cancelled_shares,0) + exec_shares_total > covered_shares * 1.005 + 1),
       COUNT(*) FILTER (WHERE covered_shares IS NOT NULL),
       ANY_VALUE(reporter_id || ' ' || symbol || ' ' || order_type) FILTER (WHERE COALESCE(cancelled_shares,0) + exec_shares_total > covered_shares * 1.005 + 1)
FROM fact

UNION ALL
-- 5. which base do price stats use? (informational)
SELECT 'V05_quote_buckets_equal_exec_here', 'INFO',
       'PI + at-quote + outside-quote shares = shares executed at this venue (within 0.5%)',
       COUNT(*) FILTER (WHERE abs(quote_bucket_shares - COALESCE(exec_shares_here,0)) > 0.005 * GREATEST(quote_bucket_shares, 1)),
       COUNT(*) FILTER (WHERE quote_bucket_shares > 0 AND is_core_retail),
       NULL
FROM fact WHERE quote_bucket_shares > 0 AND is_core_retail

UNION ALL
SELECT 'V06_quote_buckets_equal_exec_total', 'INFO',
       'PI + at-quote + outside-quote shares = executed here + away (within 0.5%)',
       COUNT(*) FILTER (WHERE abs(quote_bucket_shares - exec_shares_total) > 0.005 * GREATEST(quote_bucket_shares, 1)),
       COUNT(*) FILTER (WHERE quote_bucket_shares > 0 AND is_core_retail),
       NULL
FROM fact WHERE quote_bucket_shares > 0 AND is_core_retail

UNION ALL
-- 7. execution-speed buckets should add up to executed shares
SELECT 'V07_speed_buckets_sum', 'WARN',
       'Execution-time buckets do not sum to executed shares here or here+away (within 0.5%)',
       COUNT(*) FILTER (WHERE
            abs(s - COALESCE(exec_shares_here,0)) > 0.005 * GREATEST(s,1)
        AND abs(s - exec_shares_total)            > 0.005 * GREATEST(s,1)),
       COUNT(*), NULL
FROM (SELECT *, COALESCE(exec_lt_100us,0)+COALESCE(exec_100us_1ms,0)+COALESCE(exec_1ms_10ms,0)
              + COALESCE(exec_10ms_1s,0)+COALESCE(exec_1s_10s,0)+COALESCE(exec_10s_30s,0)
              + COALESCE(exec_30s_5m,0)+COALESCE(exec_5m_plus,0) AS s
      FROM fact WHERE exec_shares_total > 0)

UNION ALL
-- 8. values that must never be negative
SELECT 'V08_negative_nonnegative_fields', 'ERROR',
       'Negative share counts, order counts, notional, midpoint or quoted spread',
       COUNT(*) FILTER (WHERE LEAST(COALESCE(n_orders,0), COALESCE(covered_shares,0), COALESCE(covered_notional,0),
                                    COALESCE(cancelled_shares,0), COALESCE(exec_shares_here,0), COALESCE(exec_shares_away,0),
                                    COALESCE(pi_shares,0), COALESCE(at_quote_shares,0), COALESCE(out_quote_shares,0),
                                    COALESCE(avg_midpoint,0), COALESCE(avg_quoted_spread,0)) < 0),
       COUNT(*),
       ANY_VALUE(source_file || ' line ' || line_no) FILTER (WHERE LEAST(COALESCE(n_orders,0), COALESCE(covered_shares,0),
                                    COALESCE(avg_midpoint,0), COALESCE(avg_quoted_spread,0)) < 0)
FROM fact

UNION ALL
-- 9. executions without the price statistics needed to score them
SELECT 'V09_exec_without_price_stats', 'WARN',
       'Core retail rows with executions but missing midpoint, quoted or effective spread',
       COUNT(*) FILTER (WHERE avg_midpoint IS NULL OR avg_quoted_spread IS NULL OR avg_eff_spread IS NULL),
       COUNT(*), ANY_VALUE(source_file || ' line ' || line_no) FILTER (WHERE avg_midpoint IS NULL OR avg_quoted_spread IS NULL OR avg_eff_spread IS NULL)
FROM fact WHERE is_core_retail AND include_in_core AND exec_shares_total > 0

UNION ALL
-- 10. zero or locked quoted spread -> E/Q undefined
SELECT 'V10_zero_quoted_spread', 'WARN',
       'Executed rows with quoted spread <= 0 (E/Q undefined, excluded from core)',
       COUNT(*) FILTER (WHERE avg_quoted_spread <= 0), COUNT(*), NULL
FROM fact WHERE is_core_retail AND exec_shares_total > 0

UNION ALL
-- 11. reported E/Q vs effective / quoted computed from the dollar columns
SELECT 'V11_eq_inconsistent', 'WARN',
       'Reported E/Q differs from effective/quoted by more than 0.02 (after unit fix)',
       COUNT(*) FILTER (WHERE abs(eq - eq_calc) > 0.02), COUNT(*),
       ANY_VALUE(reporter_id || ' ' || symbol || ' reported=' || round(eq,4) || ' calc=' || round(eq_calc,4)) FILTER (WHERE abs(eq - eq_calc) > 0.02)
FROM fact WHERE eq_pct IS NOT NULL AND eq_calc IS NOT NULL

UNION ALL
-- 12. extreme E/Q values
SELECT 'V12_extreme_eq', 'WARN',
       'Core rows with E/Q above 3 or below -1 (fills far from the quote)',
       COUNT(*) FILTER (WHERE eq > 3 OR eq < -1), COUNT(*),
       ANY_VALUE(reporter_id || ' ' || symbol || ' eq=' || round(eq,3)) FILTER (WHERE eq > 3 OR eq < -1)
FROM core

UNION ALL
-- 13. average order notional should sit inside its size bucket
SELECT 'V13_notional_outside_bucket', 'WARN',
       'Average notional per order falls outside the row''s size bucket range',
       COUNT(*) FILTER (WHERE covered_notional / n_orders < sb.lo * 0.98
                          OR (sb.hi IS NOT NULL AND covered_notional / n_orders >= sb.hi * 1.02)),
       COUNT(*),
       ANY_VALUE(f.reporter_id || ' ' || symbol || ' bucket=' || f.size_bucket || ' avg=' || round(covered_notional / n_orders, 2))
         FILTER (WHERE covered_notional / n_orders < sb.lo * 0.98 OR (sb.hi IS NOT NULL AND covered_notional / n_orders >= sb.hi * 1.02))
FROM fact f JOIN dim_size_bucket sb USING (size_bucket)
WHERE n_orders > 0 AND covered_notional IS NOT NULL

UNION ALL
-- 14. fractional-share rows should average under one share per order
SELECT 'V14_fractional_lot_check', 'WARN',
       'FRACT rows averaging 1+ shares per order',
       COUNT(*) FILTER (WHERE covered_shares / n_orders >= 1), COUNT(*), NULL
FROM fact WHERE lot_flag = 'FRACT' AND n_orders > 0

UNION ALL
-- 15. best-available-displayed-price columns: expected blank until the odd-lot plan is live
SELECT 'V15_bdp_columns_populated', 'INFO',
       'Rows with any best-available-displayed-price field populated (blank is expected for now)',
       COUNT(*) FILTER (WHERE pi_bdp_shares IS NOT NULL OR at_bdp_shares IS NOT NULL OR out_bdp_shares IS NOT NULL),
       COUNT(*), NULL
FROM fact

UNION ALL
-- 16. every included firm should have every month
SELECT 'V16_missing_firm_months', 'ERROR',
       'Included firm has no rows for a month that other firms reported',
       COUNT(*), (SELECT COUNT(*) FROM (SELECT DISTINCT firm FROM fact WHERE include_in_core)) *
                 (SELECT COUNT(DISTINCT rpt_month) FROM fact),
       ANY_VALUE(firm || ' ' || rpt_month)
FROM (SELECT f.firm, m.rpt_month
      FROM (SELECT DISTINCT firm FROM fact WHERE include_in_core) f
      CROSS JOIN (SELECT DISTINCT rpt_month FROM fact) m
      EXCEPT
      SELECT DISTINCT firm, rpt_month FROM fact)

UNION ALL
-- 17. reporters in files that are not in firms.csv
SELECT 'V17_unmapped_reporters', 'ERROR',
       'Reporter ids in the data that are missing from config/firms.csv',
       COUNT(DISTINCT reporter_id) FILTER (WHERE firm IS NULL), COUNT(DISTINCT reporter_id),
       ANY_VALUE(reporter_id) FILTER (WHERE firm IS NULL)
FROM fact;

-- Row counts per firm-month, for eyeballing jumps between months
CREATE OR REPLACE TABLE coverage_by_firm_month AS
SELECT firm, reporter_id, rpt_month,
       COUNT(*)                                   AS n_rows,
       COUNT(DISTINCT symbol)                     AS n_symbols,
       SUM(n_orders)                              AS n_orders,
       SUM(exec_shares_total)                     AS exec_shares,
       SUM(w_dollars)                             AS exec_dollars_approx,
       SUM(CASE WHEN is_core_retail THEN w_shares END) AS core_exec_shares
FROM fact
GROUP BY ALL
ORDER BY firm, rpt_month;
