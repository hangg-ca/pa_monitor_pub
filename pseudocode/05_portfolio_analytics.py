"""
05_portfolio_analytics.py: portfolio series, benchmark, attribution, risk.   PSEUDOCODE.

Every analytic in this file starts from ONE reconstructed daily return series of
the current book, in base currency. Brokers don't give you a clean daily NAV,
so we build one.
"""

BENCHMARK = db.get_json("benchmark_def") or {"SPY": 0.80, "AGG": 0.20}

# ---------------------------------------------------------------- the series

def portfolio_series(horizon="1y"):
    """Frozen-weight, daily-rebalanced reconstruction of TODAY's book."""
    book = [p for p in enriched_positions() if has_history(p)]      # cash + barless funds excluded
    w = normalize({p.symbol: to_base(p.market_value, p.currency) for p in book})
    prices = {s: to_base_series(close_series(s), currency(s)) for s in w}  # FX series, not spot
    rets = pct_change(align(prices)).last(horizon)
    port = rets @ w
    coverage = covered_value / total_value                          # reported in the UI
    return port, rets, w, coverage


def benchmark_stats(port, bench):
    rf = mean(fred_series("DTB3").last(window)) / 252   # real risk-free rate, cached 12 h
    return dict(
        cagr=annualize(port), vol=port.std() * sqrt(252),
        sharpe=(port.mean() - rf) / port.std() * sqrt(252),   # degrades to return/vol if FRED is down
        beta=cov(port, bench) / var(bench),
        tracking_error=(port - bench).std() * sqrt(252),
        up_capture=mean(port[bench > 0]) / mean(bench[bench > 0]),
        down_capture=mean(port[bench < 0]) / mean(bench[bench < 0]),
        drawdown=drawdown_curve(port))


def attribution(rets, w, by="asset_class"):     # also sector / region / account
    contrib = (rets * w).sum()                    # per position, over the window
    return group_sum(contrib, key=by)             # benchmark-relative view alongside


# ---------------------------------------------------------------- risk

def risk(port, rets, w, covered_value):
    Σ = cov(rets)
    port_var = w @ Σ @ w
    ctr = {s: w[s] * (Σ @ w)[s] / port_var for s in w}          # contribution to risk, sums to 1
    beta = cov(port, bench) / var(bench)
    scenarios = [
        ("Equities -10%",  beta * -0.10 * covered_value),
        ("Rates +100bp",   sum(-duration(p) * 0.01 * value(p) for p in fixed_income)),
        ("Oil +20%",       regression_beta(port, oil_returns) * 0.20 * covered_value),
        ("Base ccy +5%",   -0.05 * value_of_foreign_currency_assets),
    ]                                                            # linear approximations, labeled as such
    return dict(
        vol=sqrt(port_var * 252),
        var95_1d=1.645 * port.std() * covered_value,             # parametric 1-day VaR
        effective_positions=1 / sum(w ** 2),                     # inverse HHI
        corr_matrix=corr(rets[top_n(w, 15)]),
        ctr=ctr, scenarios=scenarios)


def risk_budget(rets, w):
    """Capital share vs risk share, per position and per bucket.
    Informational flags ONLY. Deliberately no hard caps: it reports, it doesn't enforce."""
    ctr = risk(...).ctr
    rows = [{"symbol": s, "capital": w[s], "risk": ctr[s], "ratio": ctr[s] / w[s]} for s in w]
    flags = []
    if max(ctr.values()) >= 0.25:           flags.append("one position is >= 25% of portfolio risk")
    if top3_share(ctr) >= 0.50:             flags.append("top-3 positions carry >= 50% of risk")
    flags += [f"{r['symbol']} takes {r['ratio']:.1f}× more risk than capital"
              for r in rows if r["ratio"] >= 2.0 and r["risk"] >= 0.05]
    flags += [f"{b} sector: risk share far above capital share"      # >= 40% risk and
              for b in sector_buckets if over_risked(b)]             # 10+ pts over weight
    return rows, flags[:8]


# ---------------------------------------------------------------- income & options

def income():
    ttm_dps = {s: cache_get("income", s, ttl=days(7)) or ttm_dividends(s) for s in holdings}
    return projection(ttm_dps, shares=total_qty), payout_calendar(ttm_dps)


def covered_calls():
    """~35-day calls at 2.5–7.5% OTM, ETF positions only. Premium = bid, else lastPrice
    (marked). Strike chosen by moneyness. No greeks: the free source's IV is junk.
    Cached 12 h, empties included (some listings have no option chains at all)."""
    ...
