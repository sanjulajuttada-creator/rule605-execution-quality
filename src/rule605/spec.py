"""
Rule 605 file specifications (amended format, reports for August 2026 onward).

Sources
-------
Detailed report: Rule 605 NMS Plan as amended, Exhibit A
    https://www.sec.gov/files/rules/sro/nms/2025/34-103939-appendix.pdf
    Pipe-delimited ASCII, one record per security x lot size x order size x order type,
    file name [reporter id][yyyymm].txt (or .zip / .gz).
Summary report: SEC "Order Execution Summary (OES) Data Report" technical spec
    https://www.sec.gov/files/oes_data-reports-sec_rule_605.pdf
    Comma-delimited with a header row, file name [reporter id][yyyymm].csv.

Real summary files (Aug-Sep 2026) put OrderSize before OrderType, write order types
as 'M' / 'ML', and store "Pct" fields as fractions; the pipeline handles all three.

Column order matters more than header spelling: some headers in the Exhibit A PDF
are broken across lines (e.g. "CvrdOrderExctd AwayQty"), so the parser matches by
position and only *checks* the header names after stripping spaces/case.
"""

# (official header with spaces removed, our snake_case name, type)
# type: "str", "int", "num"
DETAILED_COLUMNS = [
    ("DsgntParticipant", "dsgnt_participant", "str"),
    ("RprtEntityCd", "reporter_id", "str"),
    ("RptDate", "rpt_month", "int"),
    ("Symbol", "symbol", "str"),
    ("LotSizeFlag", "lot_flag", "str"),
    ("OrderSize", "size_bucket", "int"),
    ("OrderType", "order_type", "str"),
    ("CvrdOrderCnt", "n_orders", "num"),
    ("CvrdOrderSize", "covered_notional", "num"),
    ("CvrdOrderQty", "covered_shares", "num"),
    ("CvrdOrderCnclQty", "cancelled_shares", "num"),
    ("CvrdOrderExctdQty", "exec_shares_here", "num"),
    ("CvrdOrderExctdAwayQty", "exec_shares_away", "num"),
    ("CvrdOrderQtyto100microsec", "exec_lt_100us", "num"),
    ("CvrdOrderQtyto1millisec", "exec_100us_1ms", "num"),
    ("CvrdOrderQtyto10millisec", "exec_1ms_10ms", "num"),
    ("CvrdOrderQtyto1sec", "exec_10ms_1s", "num"),
    ("CvrdOrderQtyto10sec", "exec_1s_10s", "num"),
    ("CvrdOrderQtyto30sec", "exec_10s_30s", "num"),
    ("CvrdOrderQtyto5min", "exec_30s_5m", "num"),
    ("CvrdOrderQtyOthr", "exec_5m_plus", "num"),
    ("AvgRealSprd50millisec", "rs_50ms", "num"),
    ("AvgRealSprdPct50millisec", "rs_pct_50ms", "num"),
    ("AvgRealSprd1sec", "rs_1s", "num"),
    ("AvgRealSprdPct1sec", "rs_pct_1s", "num"),
    ("AvgRealSprd15sec", "rs_15s", "num"),
    ("AvgRealSprdPct15sec", "rs_pct_15s", "num"),
    ("AvgRealSprd1min", "rs_1m", "num"),
    ("AvgRealSprdPct1min", "rs_pct_1m", "num"),
    ("AvgRealSprd5min", "rs_5m", "num"),
    ("AvgRealSprdPct5min", "rs_pct_5m", "num"),
    ("ExctdOrderMidPtAvg", "avg_midpoint", "num"),
    ("ExctdOrderAvgQuotSprd", "avg_quoted_spread", "num"),
    ("AvgEffctvSprd", "avg_eff_spread", "num"),
    ("AvgEffctvSprdPct", "avg_eff_spread_pct", "num"),
    ("AvgEFQPct", "eq_pct", "num"),
    ("ExctdPIOrdersQty", "pi_shares", "num"),
    ("ExctdPIOrdWghtdAvgAmtPerShare", "pi_amt_per_share", "num"),
    ("ExctdPIOrdWghtdAvgTime", "pi_avg_time_ms", "num"),
    ("ExctdOrderAtQuotQty", "at_quote_shares", "num"),
    ("ExctdAtQuotOrdWghtdAvgTime", "at_quote_avg_time_ms", "num"),
    ("ExctdOrderOutQuotQty", "out_quote_shares", "num"),
    ("ExctdOutQuotOrdWghtdAvgAmt", "out_quote_amt_per_share", "num"),
    ("ExctdOutQuotOrdWghtdAvgTime", "out_quote_avg_time_ms", "num"),
    ("ExctdPIOrderRltvBestPrQty", "pi_bdp_shares", "num"),
    ("ExctdPIOrderRltvBestPrWghtdAvg", "pi_bdp_amt_per_share", "num"),
    ("ExctdOrderAtBestPrQty", "at_bdp_shares", "num"),
    ("ExctdOrderOutBestPrQty", "out_bdp_shares", "num"),
    ("ExctdOrderOutBestPrWghtdAvgAmt", "out_bdp_amt_per_share", "num"),
    ("ExctdOrderSizeBnchmrkQty", "size_benchmark_shares", "num"),
    ("ExctdSIOutsizedQty", "size_improved_excess_shares", "num"),
    ("FilledOrderCnt", "n_filled_orders", "num"),
    ("RegExctdOrderQty", "reg_exec_shares", "num"),
    ("RegExctdOrderOnXchngQty", "reg_exec_shares_on_exchange", "num"),
    ("FilledOrderWghtdAvgTime", "filled_avg_time_ms", "num"),
]
assert len(DETAILED_COLUMNS) == 55

SUMMARY_COLUMNS = [
    ("DsgntParticipant", "dsgnt_participant", "str"),
    ("RprtEntityCd", "reporter_id", "str"),
    ("RptDate", "rpt_month", "int"),
    ("Sp500", "sp500_flag", "str"),
    ("OrderType", "order_type", "str"),
    ("OrderSize", "size_bucket", "int"),
    ("AvgOrderQty", "avg_order_shares", "num"),
    ("AvgOrderSize", "avg_order_notional", "num"),
    ("ExctdOrderMidPtAvg", "avg_midpoint", "num"),
    ("PctExctdAtQuotOrBetter", "pct_at_quote_or_better", "num"),
    ("PctExctdPI", "pct_price_improved", "num"),
    ("WghtdAvgPctPI", "avg_pct_price_improvement", "num"),
    ("AvgEffctvSprdPct", "avg_eff_spread_pct", "num"),
    ("AvgPctQuotSprd", "avg_quoted_spread_pct", "num"),
    ("AvgEFQPct", "eq_pct", "num"),
    ("AvgRealSprdPct15sec", "rs_pct_15s", "num"),
    ("AvgRealSprdPct1min", "rs_pct_1m", "num"),
    ("WghtdAvgExctnTime", "avg_exec_time_ms", "num"),
]
assert len(SUMMARY_COLUMNS) == 18

DESIGNATED_PARTICIPANTS = {
    "A": "NYSE American", "Z": "Cboe BZX", "Y": "Cboe BYX", "B": "Nasdaq BX",
    "M": "NYSE Texas", "C": "NYSE National", "J": "Cboe EDGA", "K": "Cboe EDGX",
    "Q": "Nasdaq", "T": "FINRA", "N": "NYSE", "P": "NYSE Arca", "X": "Nasdaq PSX",
    "V": "IEX", "L": "LTSE", "H": "MIAX", "U": "MEMX", "G": "24X",
}

ORDER_TYPES = {
    # code: (label, is_core_retail)
    "MXXNN": ("Market", True),
    "LYNNN": ("Marketable limit", True),
    "LYNYN": ("Marketable IOC", False),
    "LNYNN": ("Midpoint-or-better limit", False),
    "LNYYN": ("Midpoint-or-better limit IOC", False),
    "LNNNN": ("Executable non-marketable limit", False),
    "LNNYN": ("Executable non-marketable IOC", False),
    "MXXNY": ("Executable stop market", False),
    "LYNNY": ("Executable stop marketable limit", False),
    "LNNNY": ("Executable stop non-marketable limit", False),
}

# size bucket code -> (label, lower $, upper $ exclusive, sort order)
SIZE_BUCKETS = {
    0: ("< $250", 0, 250, 1),
    250: ("$250 - $1k", 250, 1_000, 2),
    1000: ("$1k - $5k", 1_000, 5_000, 3),
    5000: ("$5k - $10k", 5_000, 10_000, 4),
    10000: ("$10k - $20k", 10_000, 20_000, 5),
    20000: ("$20k - $50k", 20_000, 50_000, 6),
    50000: ("$50k - $200k", 50_000, 200_000, 7),
    200000: (">= $200k", 200_000, None, 8),
    199999: ("All < $200k (summary only)", 0, 200_000, 9),
}

LOT_FLAGS = {"FRACT": "Fractional (< 1 share)", "ODD": "Odd lot", "ROUND": "Round lot"}


def norm_header(h: str) -> str:
    """Compare headers ignoring spaces, case, BOMs and quotes."""
    return h.replace("﻿", "").replace('"', "").replace(" ", "").strip().lower()
