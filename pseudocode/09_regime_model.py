"""
09_regime_model.py: growth × inflation quadrants.                   PSEUDOCODE.

            inflation ≥ 0     inflation < 0
growth ≥ 0  Reflation         Goldilocks
growth < 0  Stagflation       Deflation

Two independent, toggleable methods in one payload, because the economy and
the market don't always agree (in 2022 the data said "hot economy" while
markets priced stagflation).

Design principles, all learned the hard way:
  1. Every number traceable by hand. HMMs and Kalman/HP filters were tried and
     rejected as complexity without signal. The only smoothing is a 3-month EMA.
  2. The target is the regime people and markets actually FELT. If a version
     contradicts felt history, that's a bug, not an insight.
  3. Direction matters as much as level. Disinflation from a high level must read
     as falling inflation. Absolute anchors (e.g. "above 2% = high") are banned:
     one froze 2022-26 into a single endless stagflation.
"""

# ---------------------------------------------------------------- method A: hard macro data

GROWTH_BLOCKS = {          # H.O.P.E. sequence (Housing → Orders → Profits → Employment)
    "Housing":    ["PERMIT", "HOUST"],
    "Orders":     ["AMTMNO", "NEWORDER"],
    "Profits":    ["CP"],                                  # quarterly, forward-filled
    "Employment": ["PAYEMS", "-ICSA", "-UNRATE"],          # minus = inverted
    "Activity":   ["INDPRO", "RRSFS"],
}   # no sentiment surveys: one sits structurally low post-2021 and pinned the axis
INFLATION = ["CPI YoY", "core CPI YoY", "CPI 6m impulse", "core 6m impulse", "PPI YoY", "T10YIE"]

def macro_scores():
    z = lambda s: clip(zscore(s, trailing_years=10), -3, 3)
    G = ema3(mean(mean(z(fred(sid)) for sid in block) for block in GROWTH_BLOCKS.values()))
    I = ema3(mean(z(series) for series in INFLATION))
    return G, I                                            # monthly

# ---------------------------------------------------------------- method B: asset prices

def market_scores():                                       # "what is being repriced", ~2010+
    r3 = {k: trailing_z(return_3m(k)) for k in ("SPY", "HYG-IEF", "DBC", "GLD", "TLT", "TIP-IEF")}
    G = r3["SPY"] + r3["HYG-IEF"] + r3["DBC"] - r3["TLT"]
    I = r3["TIP-IEF"] + r3["DBC"] + r3["GLD"] - r3["TLT"]
    return G, I

# ---------------------------------------------------------------- per method

def method_view(G, I):
    regime = quadrant(G, I)
    return dict(
        timeline=regime, trail_12m=list(zip(G, I))[-12:],
        transitions=empirical_3m_ahead_odds(regime, conditioned_on=drift_3m(G, I),
                                            shrink_toward_unconditional=24),
        forecast=var3_forecast(G, I, horizon=6),   # companion form → forecast covariance →
                                                   # bivariate-normal quadrant probabilities
                                                   # (hand-rolled integration, no scipy)
        playbook=per_regime_annualized_returns(holdings + watchlist,
                                               require_hit_rate=0.5))   # else it's all lottery tickets

def view():
    out = {"methods": {"macro": method_view(*macro_scores()),
                       "markets": method_view(*market_scores())},
           "crosscheck": fingerprint_cosine_softmax(last_3m_basket_z())}
    if all_methods_ok(out):
        cache_set("regime", "view", out)           # a partial view is served but NEVER cached
    return out

# Regression test = a year map: 1974/1980 stagflation, 90s goldilocks, 2009 deflation,
# 2021 reflation, 2022 macro-reflation vs market-stagflation. A change that breaks
# those years is wrong.
