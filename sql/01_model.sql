-- =====================================================================
-- 01_model.sql  -  build the analysis table from parsed detailed reports
-- Inputs (created by build_db.py):
--   raw_detailed, raw_summary      parsed parquet files
--   dim_firm, dim_order_type, dim_size_bucket, dim_lot_flag
--   unit_scale                     per-reporter unit factors (see 00 unit detection)
--   sp500_members                  optional symbol list (may be empty)
-- Output: fact  (one row per firm x month x symbol x lot x size x order type)
-- =====================================================================

CREATE OR REPLACE TABLE fact AS
WITH base AS (
    SELECT
        d.*,
        COALESCE(d.exec_shares_here, 0) + COALESCE(d.exec_shares_away, 0)                       AS exec_shares_total,
        COALESCE(d.pi_shares, 0) + COALESCE(d.at_quote_shares, 0) + COALESCE(d.out_quote_shares, 0) AS quote_bucket_shares
    -- keep one row per natural key; duplicates are counted in validation check V01
    FROM (SELECT * FROM raw_detailed
          QUALIFY ROW_NUMBER() OVER (PARTITION BY reporter_id, rpt_month, symbol, lot_flag, size_bucket, order_type
                                     ORDER BY source_file, line_no) = 1) d
),
weighted AS (
    SELECT
        b.*,
        -- Price statistics are averages over executed shares. For market and marketable
        -- limit orders every executed share is either price-improved, at the quote, or
        -- outside the quote, so that sum is the natural weight. Fall back to executed shares.
        CASE WHEN b.quote_bucket_shares > 0 THEN b.quote_bucket_shares ELSE b.exec_shares_total END AS w_shares
    FROM base b
),
symbol_price AS (   -- one price per symbol-month, shared by all firms, for price tiers
    SELECT rpt_month, symbol,
           SUM(w_shares * avg_midpoint) / NULLIF(SUM(CASE WHEN avg_midpoint > 0 THEN w_shares END), 0) AS sym_mid
    FROM weighted
    WHERE avg_midpoint > 0
    GROUP BY 1, 2
)
SELECT
    w.*,
    f.firm,
    f.entity_type,
    f.include_in_core,
    ot.order_type_label,
    ot.is_core_retail,
    sb.size_label,
    sb.size_sort,
    lf.lot_label,
    sp.sym_mid,
    CASE WHEN sp.sym_mid IS NULL THEN 'unknown'
         WHEN sp.sym_mid < 5   THEN '1: under $5'
         WHEN sp.sym_mid < 50  THEN '2: $5 - $50'
         WHEN sp.sym_mid < 200 THEN '3: $50 - $200'
         ELSE '4: $200+' END                                                   AS price_tier,
    CASE WHEN (SELECT COUNT(*) FROM sp500_members) = 0 THEN 'unknown'
         WHEN w.symbol IN (SELECT symbol FROM sp500_members) THEN 'Y' ELSE 'N' END AS sp500_flag,

    -- dollar weight: executed shares x average midpoint
    w.w_shares * w.avg_midpoint                                                AS w_dollars,
    w.n_orders                                                                 AS w_orders,

    -- E/Q as a fraction (0 = midpoint, 1 = at the quote). Reported value, unit-normalized,
    -- falling back to effective / quoted computed from the dollar columns.
    COALESCE(w.eq_pct * us.eq_to_fraction,
             w.avg_eff_spread / NULLIF(w.avg_quoted_spread, 0))                AS eq,
    w.avg_eff_spread / NULLIF(w.avg_quoted_spread, 0)                          AS eq_calc,

    -- spreads in basis points of the midpoint
    COALESCE(w.avg_eff_spread_pct * us.effpct_to_bps,
             1e4 * w.avg_eff_spread / NULLIF(w.avg_midpoint, 0))               AS eff_spread_bps,
    1e4 * w.avg_quoted_spread / NULLIF(w.avg_midpoint, 0)                      AS quoted_spread_bps,
    1e4 * w.rs_1s / NULLIF(w.avg_midpoint, 0)                                  AS realized_1s_bps,
    1e4 * w.rs_1m / NULLIF(w.avg_midpoint, 0)                                  AS realized_1m_bps,

    -- price improvement vs the NBBO, net of shares filled outside the quote
    (COALESCE(w.pi_shares, 0) * COALESCE(w.pi_amt_per_share, 0)
       - COALESCE(w.out_quote_shares, 0) * COALESCE(w.out_quote_amt_per_share, 0))
       / NULLIF(w.w_shares, 0)                                                 AS net_pi_per_share,
    1e4 * (COALESCE(w.pi_shares, 0) * COALESCE(w.pi_amt_per_share, 0)
       - COALESCE(w.out_quote_shares, 0) * COALESCE(w.out_quote_amt_per_share, 0))
       / NULLIF(w.w_shares * w.avg_midpoint, 0)                                AS net_pi_bps,
    COALESCE(w.pi_shares, 0) / NULLIF(w.w_shares, 0)                           AS pct_pi,
    (COALESCE(w.pi_shares, 0) + COALESCE(w.at_quote_shares, 0)) / NULLIF(w.w_shares, 0) AS pct_at_or_better,
    COALESCE(w.pi_shares, 0) * COALESCE(w.pi_amt_per_share, 0)                 AS total_pi_dollars
FROM weighted w
LEFT JOIN dim_firm f          ON f.reporter_id = w.reporter_id
LEFT JOIN dim_order_type ot   ON ot.order_type = w.order_type
LEFT JOIN dim_size_bucket sb  ON sb.size_bucket = w.size_bucket
LEFT JOIN dim_lot_flag lf     ON lf.lot_flag = w.lot_flag
LEFT JOIN symbol_price sp     ON sp.rpt_month = w.rpt_month AND sp.symbol = w.symbol
LEFT JOIN unit_scale us       ON us.reporter_id = w.reporter_id;

-- The retail comparison set: six wholesalers, market + marketable limit, under $200k,
-- rows that actually executed and have a usable quoted spread.
CREATE OR REPLACE VIEW core AS
SELECT *
FROM fact
WHERE include_in_core
  AND is_core_retail
  AND size_bucket < 200000
  AND w_shares > 0
  AND avg_quoted_spread > 0
  AND avg_midpoint > 0
  AND eq IS NOT NULL
  AND eff_spread_bps IS NOT NULL;
