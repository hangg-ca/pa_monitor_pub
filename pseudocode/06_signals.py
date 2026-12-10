"""
06_signals.py: transparent rule-based technical scan.               PSEUDOCODE.

Two universes: my holdings AND an ETF watchlist (sectors, countries, factors,
commodities). Six independent votes in {-1, 0, +1} sum to a score in [-6, +6].
Every vote is its own column in the UI, so you can judge each component
yourself. No ML, no prediction, no sizing. Not advice.
"""

def score(closes, momentum_quartile):
    if len(closes) < 260:
        return None                                     # need ~1 year of history
    votes = {
        "rsi":   +1 if rsi(closes, 14) < 30 else -1 if rsi(closes, 14) > 70 else 0,
        "div":   rsi_divergence(closes),                # +1 price lower low & RSI higher low; -1 mirror
        "pctB":  +1 if bollinger_pct_b(closes) < 0 else -1 if bollinger_pct_b(closes) > 1 else 0,
        "z200":  +1 if z_from_200dma(closes) <= -2 else -1 if z_from_200dma(closes) >= 2.5 else 0,
        "trend": +1 if closes[-1] > sma(200) and sma(50) > sma(200)
                 else -1 if closes[-1] < sma(200) and sma(50) < sma(200) else 0,
        "mom":   +1 if momentum_quartile == 4 else -1 if momentum_quartile == 1 else 0,
    }
    s = sum(votes.values())
    badge = ("Strong Buy" if s >= 3 else "Buy" if s == 2 else
             "Strong Sell" if s <= -3 else "Sell" if s == -2 else "Neutral")
    return s, badge, votes, named_setup(votes)    # e.g. "washed-out in uptrend", "extended"


def z_from_200dma(closes):
    resid = closes[-200:] - rolling_sma(closes, 200)[-200:]
    return (closes[-1] - sma(200)) / resid.std()        # "+2.3σ above trend" is a cleaner
                                                        # fade trigger than a raw oscillator

def momentum_12_1(closes):
    return closes[-22] / closes[-252] - 1               # 12-month return excluding the last month


def scan():
    rows = []
    for universe in (holdings(), watchlist()):
        mom = {s: momentum_12_1(c) for s, c in universe.items()}
        q = quartiles(mom)                              # ranked WITHIN its own universe
        rows += [row(s, *score(c, q[s])) for s, c in universe.items()]
    return rows      # thresholds documented in a methodology doc that must stay in sync
