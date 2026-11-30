-- =====================================================================
-- 07_standardized_by_tier.sql  -  like-for-like comparison inside each
-- price tier, plus each firm's own mix across tiers.
-- Separates "who prices cheap stocks best" from "who prices expensive
-- stocks best", which the overall lenses blend together.
-- =====================================================================

CREATE OR REPLACE TABLE symbol_tier AS
SELECT DISTINCT rpt_month, symbol, price_tier FROM core;

CREATE OR REPLACE TABLE standardized_by_tier AS
SELECT f.lens, f.rpt_month, t.price_tier, f.firm,
       SUM(m.w_market * f.eq_firm) / SUM(m.w_market) AS eq_standardized,
       SUM(f.w_firm * f.eq_firm) / SUM(f.w_firm)     AS eq_raw_common,
       COUNT(*)                                       AS n_common_cells,
       RANK() OVER (PARTITION BY f.lens, f.rpt_month, t.price_tier
                    ORDER BY SUM(m.w_market * f.eq_firm) / SUM(m.w_market)) AS rank_standardized
FROM common_firm_cells f
JOIN common_cell_weights m USING (lens, rpt_month, symbol, order_type, size_bucket, lot_flag)
JOIN symbol_tier t USING (rpt_month, symbol)
GROUP BY f.lens, f.rpt_month, t.price_tier, f.firm
ORDER BY f.lens, f.rpt_month, t.price_tier, rank_standardized;

-- how each firm's own volume is spread across tiers (the "mix")
CREATE OR REPLACE TABLE tier_mix AS
SELECT rpt_month, firm, price_tier,
       SUM(w_shares)  / SUM(SUM(w_shares))  OVER (PARTITION BY rpt_month, firm) AS share_of_firm_shares,
       SUM(w_dollars) / SUM(SUM(w_dollars)) OVER (PARTITION BY rpt_month, firm) AS share_of_firm_dollars,
       SUM(n_orders)  / SUM(SUM(n_orders))  OVER (PARTITION BY rpt_month, firm) AS share_of_firm_orders
FROM core
GROUP BY rpt_month, firm, price_tier
ORDER BY rpt_month, firm, price_tier;
