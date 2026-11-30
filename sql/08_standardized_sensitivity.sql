-- =====================================================================
-- 08_standardized_sensitivity.sql  -  robustness of the LIKE-FOR-LIKE ranking
-- Same common cells as 04; each scenario drops rows or clips E/Q, then
-- re-standardizes with market weights built from the same remaining rows.
-- =====================================================================

CREATE OR REPLACE TABLE standardized_sensitivity AS
WITH r AS (
    SELECT cw.lens, cw.firm, cw.rpt_month, cw.symbol, cw.order_type, cw.size_bucket, cw.lot_flag,
           cw.sp500_flag, cw.w, cw.eq
    FROM core_weighted cw
    JOIN common_cells cc USING (rpt_month, symbol, order_type, size_bucket, lot_flag)
    WHERE cw.w > 0
),
scen AS (
    SELECT 'a. baseline' AS scenario, *, eq AS eq_s FROM r
    UNION ALL SELECT 'b. excl. market orders >= $20k', *, eq FROM r
        WHERE NOT (order_type = 'MXXNN' AND size_bucket >= 20000)
    UNION ALL SELECT 'c. excl. all S&P 500 market orders', *, eq FROM r
        WHERE NOT (order_type = 'MXXNN' AND sp500_flag = 'Y')
    UNION ALL SELECT 'd. E/Q clipped to [-2, 2]', *, LEAST(GREATEST(eq, -2), 2) FROM r
),
cells AS (
    SELECT scenario, lens, rpt_month, firm, symbol, order_type, size_bucket, lot_flag,
           SUM(w) AS w_firm, SUM(w * eq_s) / SUM(w) AS eq_firm
    FROM scen GROUP BY ALL
),
mkt AS (
    SELECT scenario, lens, rpt_month, symbol, order_type, size_bucket, lot_flag, SUM(w_firm) AS w_market
    FROM cells GROUP BY ALL
)
SELECT c.scenario, c.lens, c.rpt_month, c.firm,
       SUM(m.w_market * c.eq_firm) / SUM(m.w_market) AS eq_standardized,
       RANK() OVER (PARTITION BY c.scenario, c.lens, c.rpt_month
                    ORDER BY SUM(m.w_market * c.eq_firm) / SUM(m.w_market)) AS rank_standardized
FROM cells c
JOIN mkt m USING (scenario, lens, rpt_month, symbol, order_type, size_bucket, lot_flag)
GROUP BY c.scenario, c.lens, c.rpt_month, c.firm
ORDER BY c.scenario, c.lens, c.rpt_month, rank_standardized;
