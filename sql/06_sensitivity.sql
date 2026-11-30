-- =====================================================================
-- 06_sensitivity.sql  -  does the ranking survive reasonable changes?
-- Each scenario re-ranks firms per month and lens. If a firm's rank only
-- holds in the baseline, the write-up should say so.
-- =====================================================================

-- the 10 biggest names by total dollar volume across all firms, per month
CREATE OR REPLACE TABLE top10_symbols AS
SELECT rpt_month, symbol
FROM (SELECT rpt_month, symbol,
             ROW_NUMBER() OVER (PARTITION BY rpt_month ORDER BY SUM(w_dollars) DESC) AS rn
      FROM core GROUP BY rpt_month, symbol)
WHERE rn <= 10;

CREATE OR REPLACE TABLE sensitivity AS
WITH base AS (
    SELECT cw.lens, cw.firm, cw.rpt_month, cw.w, cw.eq, cw.eff_spread_bps, cw.quoted_spread_bps,
           cw.order_type, cw.size_bucket, cw.price_tier, cw.sp500_flag, cw.lot_flag,
           (t.symbol IS NOT NULL) AS is_top10
    FROM core_weighted cw
    LEFT JOIN top10_symbols t USING (rpt_month, symbol)
    WHERE cw.w > 0
),
scen AS (
    SELECT 'a. baseline' AS scenario, lens, firm, rpt_month, w * eq AS num, w AS den FROM base
    UNION ALL
    SELECT 'b. excl. market orders >= $20k', lens, firm, rpt_month, w * eq, w FROM base
     WHERE NOT (order_type = 'MXXNN' AND size_bucket >= 20000)
    UNION ALL
    SELECT 'c. excl. top-10 symbols', lens, firm, rpt_month, w * eq, w FROM base WHERE NOT is_top10
    UNION ALL
    SELECT 'd. excl. stocks under $5', lens, firm, rpt_month, w * eq, w FROM base WHERE price_tier <> '1: under $5'
    UNION ALL
    SELECT 'e. E/Q clipped to [-1, 3]', lens, firm, rpt_month, w * LEAST(GREATEST(eq, -1), 3), w FROM base
    UNION ALL
    SELECT 'f. ratio of averages (eff / quoted)', lens, firm, rpt_month, w * eff_spread_bps, w * quoted_spread_bps FROM base
    UNION ALL
    SELECT 'g. excl. all S&P 500 market orders', lens, firm, rpt_month, w * eq, w FROM base
     WHERE NOT (order_type = 'MXXNN' AND sp500_flag = 'Y')
    UNION ALL
    -- Jane Street and SIG report no fractional-share rows at all; drop them for everyone
    SELECT 'h. excl. fractional-share orders', lens, firm, rpt_month, w * eq, w FROM base WHERE lot_flag <> 'FRACT'
    UNION ALL
    SELECT 'i. E/Q clipped to [-2, 2]', lens, firm, rpt_month, w * LEAST(GREATEST(eq, -2), 2), w FROM base
)
SELECT scenario, lens, rpt_month, firm,
       SUM(num) / NULLIF(SUM(den), 0) AS eq,
       RANK() OVER (PARTITION BY scenario, lens, rpt_month ORDER BY SUM(num) / NULLIF(SUM(den), 0)) AS rank
FROM scen
GROUP BY scenario, lens, rpt_month, firm
ORDER BY scenario, lens, rpt_month, rank;
