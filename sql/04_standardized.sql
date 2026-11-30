-- =====================================================================
-- 04_standardized.sql  -  separate execution skill from order mix
--
-- Problem: firms receive different orders (different stocks, sizes, order types).
-- A firm can look better just because its orders are easier.
--
-- Approach:
--   cell = month x symbol x order type x size bucket x lot flag
--   common cells = cells where EVERY included firm executed that month
--   standardized E/Q for a firm = average of its cell E/Qs using the SAME
--   weights for everyone (the whole market's volume in each cell)
--
-- Decomposition for each firm (all in E/Q units, lower = better):
--   raw (all its cells)  - standardized
--     = [raw all - raw on common cells]        coverage effect: stocks/sizes only some firms trade
--     + [raw on common - standardized]         mix effect: same cells, different volume mix
-- =====================================================================

CREATE OR REPLACE TABLE firms_per_month AS
SELECT rpt_month, COUNT(DISTINCT firm) AS n_firms
FROM core GROUP BY 1;

CREATE OR REPLACE TABLE common_cells AS
SELECT c.rpt_month, c.symbol, c.order_type, c.size_bucket, c.lot_flag
FROM core c
JOIN firms_per_month m USING (rpt_month)
GROUP BY c.rpt_month, c.symbol, c.order_type, c.size_bucket, c.lot_flag, m.n_firms
HAVING COUNT(DISTINCT c.firm) = m.n_firms;

-- firm x cell values on the common support, one row per lens
CREATE OR REPLACE TABLE common_firm_cells AS
SELECT cw.lens, cw.firm, cw.rpt_month, cw.symbol, cw.order_type, cw.size_bucket, cw.lot_flag,
       SUM(cw.w)                       AS w_firm,
       SUM(cw.w * cw.eq) / SUM(cw.w)   AS eq_firm
FROM core_weighted cw
JOIN common_cells cc USING (rpt_month, symbol, order_type, size_bucket, lot_flag)
WHERE cw.w > 0
GROUP BY ALL;

-- market weight per cell = all included firms' volume in that cell
CREATE OR REPLACE TABLE common_cell_weights AS
SELECT lens, rpt_month, symbol, order_type, size_bucket, lot_flag, SUM(w_firm) AS w_market
FROM common_firm_cells
GROUP BY ALL;

CREATE OR REPLACE TABLE standardized_metrics AS
WITH std AS (
    SELECT f.lens, f.firm, f.rpt_month,
           SUM(m.w_market * f.eq_firm) / SUM(m.w_market) AS eq_standardized,
           SUM(f.w_firm * f.eq_firm) / SUM(f.w_firm)     AS eq_raw_common,
           SUM(f.w_firm)                                  AS w_common,
           COUNT(*)                                       AS n_common_cells
    FROM common_firm_cells f
    JOIN common_cell_weights m USING (lens, rpt_month, symbol, order_type, size_bucket, lot_flag)
    GROUP BY ALL
),
raw_all AS (
    SELECT lens, firm, rpt_month, SUM(w_eq) / SUM(w) AS eq_raw_all, SUM(w) AS w_all
    FROM agg_cells GROUP BY ALL
)
SELECT s.lens, s.firm, s.rpt_month,
       r.eq_raw_all,
       s.eq_raw_common,
       s.eq_standardized,
       r.eq_raw_all - s.eq_raw_common     AS coverage_effect,
       s.eq_raw_common - s.eq_standardized AS mix_effect,
       s.w_common / r.w_all               AS share_of_volume_in_common_cells,
       s.n_common_cells,
       RANK() OVER (PARTITION BY s.lens, s.rpt_month ORDER BY r.eq_raw_all)      AS rank_raw,
       RANK() OVER (PARTITION BY s.lens, s.rpt_month ORDER BY s.eq_standardized) AS rank_standardized
FROM std s JOIN raw_all r USING (lens, firm, rpt_month)
ORDER BY s.lens, s.rpt_month, rank_standardized;
