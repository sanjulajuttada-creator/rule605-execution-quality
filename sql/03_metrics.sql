-- =====================================================================
-- 03_metrics.sql  -  rankings under three weighting lenses
--   shares  : every executed share counts the same (how the reports are built)
--   dollars : every executed dollar counts the same (shares x midpoint)
--   orders  : every order counts the same (closest to a typical customer)
-- =====================================================================

-- Long table: one copy of each core row per weighting lens
CREATE OR REPLACE VIEW core_weighted AS
SELECT c.*, l.lens,
       CASE l.lens WHEN 'shares' THEN c.w_shares
                   WHEN 'dollars' THEN c.w_dollars
                   WHEN 'orders' THEN c.w_orders END AS w
FROM core c
CROSS JOIN (VALUES ('shares'), ('dollars'), ('orders')) AS l(lens);

-- Additive building blocks. Tableau (or anyone) can re-aggregate these correctly:
--   weighted average of X  = SUM(w_x) / SUM(w)
-- Never average the averages.
CREATE OR REPLACE TABLE agg_cells AS
SELECT
    lens, firm, rpt_month, order_type_label, size_bucket, size_label, size_sort,
    lot_flag, price_tier, sp500_flag,
    SUM(w)                                   AS w,
    SUM(w * eq)                              AS w_eq,
    SUM(w * eff_spread_bps)                  AS w_eff_bps,
    SUM(w * quoted_spread_bps)               AS w_quoted_bps,
    SUM(w * net_pi_bps)                      AS w_net_pi_bps,
    SUM(w * pct_pi)                          AS w_pct_pi,
    SUM(w * pct_at_or_better)                AS w_pct_at_or_better,
    SUM(w * realized_1s_bps)                 AS w_realized_1s_bps,
    SUM(w * realized_1m_bps)                 AS w_realized_1m_bps,
    SUM(w) FILTER (WHERE realized_1s_bps IS NOT NULL) AS w_has_rs1s,
    SUM(w) FILTER (WHERE realized_1m_bps IS NOT NULL) AS w_has_rs1m,
    SUM(total_pi_dollars)                    AS total_pi_dollars,
    SUM(w_shares)                            AS exec_shares,
    SUM(w_dollars)                           AS exec_dollars,
    SUM(n_orders)                            AS n_orders,
    COUNT(*)                                 AS n_rows
FROM core_weighted
WHERE w > 0
GROUP BY ALL;

-- Headline table: firm x month x lens
CREATE OR REPLACE TABLE firm_month_metrics AS
SELECT
    lens, firm, rpt_month,
    SUM(w_eq) / SUM(w)                                   AS eq_avg,            -- average of row E/Qs
    SUM(w_eff_bps) / NULLIF(SUM(w_quoted_bps), 0)        AS eq_ratio_of_avgs,  -- avg effective / avg quoted
    SUM(w_eff_bps) / SUM(w)                              AS eff_spread_bps,
    SUM(w_net_pi_bps) / SUM(w)                           AS net_pi_bps,
    SUM(w_pct_pi) / SUM(w)                               AS pct_price_improved,
    SUM(w_pct_at_or_better) / SUM(w)                     AS pct_at_or_better,
    SUM(w_realized_1s_bps) / NULLIF(SUM(w_has_rs1s), 0)  AS realized_1s_bps,
    SUM(w_realized_1m_bps) / NULLIF(SUM(w_has_rs1m), 0)  AS realized_1m_bps,
    SUM(w_eff_bps) / SUM(w)
      - SUM(w_realized_1m_bps) / NULLIF(SUM(w_has_rs1m), 0) AS price_impact_1m_bps,
    SUM(total_pi_dollars)                                AS total_pi_dollars,   -- scale, not quality
    SUM(exec_shares)                                     AS exec_shares,
    SUM(exec_dollars)                                    AS exec_dollars,
    SUM(n_orders)                                        AS n_orders
FROM agg_cells
GROUP BY ALL;

CREATE OR REPLACE TABLE firm_month_ranks AS
SELECT *,
       RANK() OVER (PARTITION BY lens, rpt_month ORDER BY eq_avg ASC)           AS rank_eq,
       RANK() OVER (PARTITION BY lens, rpt_month ORDER BY eq_ratio_of_avgs ASC) AS rank_eq_ratio,
       RANK() OVER (PARTITION BY lens, rpt_month ORDER BY net_pi_bps DESC)      AS rank_net_pi
FROM firm_month_metrics;

-- Does the ranking flip between lenses? One row per firm-month, ranks side by side.
CREATE OR REPLACE TABLE rank_flip AS
SELECT firm, rpt_month,
       MAX(rank_eq) FILTER (WHERE lens = 'shares')  AS rank_by_shares,
       MAX(rank_eq) FILTER (WHERE lens = 'dollars') AS rank_by_dollars,
       MAX(rank_eq) FILTER (WHERE lens = 'orders')  AS rank_by_orders,
       MAX(eq_avg)  FILTER (WHERE lens = 'shares')  AS eq_by_shares,
       MAX(eq_avg)  FILTER (WHERE lens = 'dollars') AS eq_by_dollars,
       MAX(eq_avg)  FILTER (WHERE lens = 'orders')  AS eq_by_orders
FROM firm_month_ranks
GROUP BY ALL
ORDER BY rpt_month, rank_by_shares;
