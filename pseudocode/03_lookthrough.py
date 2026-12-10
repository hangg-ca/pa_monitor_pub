"""
03_lookthrough.py: recursive ETF decomposition.                     PSEUDOCODE.

"How much of my book is really in one mega-cap?" Top-10 holdings lists
undercount it, and funds of funds (an equal-weight ETF holding sector ETFs)
hide it entirely. So decompose recursively, with full index constituents
where the issuer publishes them.
"""

MAX_DEPTH = 3


def lookthrough(positions, fx):
    exposure = defaultdict(lambda: {"weight": 0.0, "via": set()})
    total = sum(to_base(p.market_value, p.currency, fx) for p in positions)   # FX-converted!

    for p in positions:
        w = to_base(p.market_value, p.currency, fx) / total
        explode(p.symbol, w, path=[p.symbol], exposure=exposure, depth=0)

    coverage = sum(e["weight"] for e in exposure.values() if not e.get("opaque"))
    return sorted(exposure.items(), key=weight, reverse=True), coverage


def explode(symbol, weight, path, exposure, depth):
    holdings = None
    if depth < MAX_DEPTH and looks_like_fund(symbol, depth):    # only probe fund-like children
        holdings = etf_holdings(symbol)                         # cached 24 h, empties negative-cached

    if not holdings:                                            # a stock, or an opaque fund
        exposure[symbol]["weight"] += weight
        exposure[symbol]["via"].add(" → ".join(path))           # "held via" chain for the UI
        return

    for child, child_w in holdings:
        if child in path:
            continue                                            # cycle guard
        explode(child, weight * child_w, path + [child], exposure, depth + 1)


def etf_holdings(symbol):
    return (cache_get("etf_holdings", symbol, ttl=hours(24))
            or issuer_full_constituents(symbol)      # e.g. issuer daily holdings files
            or yahoo_top_holdings(symbol)            # fallback: top-N only, flagged partial
            or NEGATIVE)                             # cache the miss too
