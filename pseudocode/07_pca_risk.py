"""
07_pca_risk.py: statistical risk factors you can actually read.    PSEUDOCODE.

Correlation-PCA on 1 year of daily base-currency returns. Raw principal
components are unreadable ("PC2 = 0.31·A − 0.12·B ..."), so each one is NAMED
after the market proxy it moves with most. Plain numpy, no sklearn.
"""

PROXIES = {"US equity": "SPY", "Duration": "TLT", "Credit": ("HYG", "-LQD"),
           "Growth vs market": ("QQQ", "-SPY"), "USD/CAD": "USDCAD=X",
           "Gold": "GLD", "Oil": "CL=F", "Crypto": "BTC-USD"}


def fit():                                            # refit MONTHLY, cached
    R = standardize(daily_returns(holdings(), window="1y"))
    eigvals, eigvecs = numpy.linalg.eigh(corr(R))     # sort descending
    scores = R @ eigvecs
    names, used = [], set()
    for k in range(n_components):                     # greedy, each proxy used once
        best, c = max(((p, corr(scores[:, k], proxy_returns(p))) for p in PROXIES if p not in used),
                      key=lambda t: abs(t[1]))
        if abs(c) >= 0.25:
            names.append(best); used.add(best)
            if c < 0: flip_sign(k)                    # factor moves WITH its proxy
        else:
            names.append(f"Statistical #{k + 1}")
    return Model(eigvals, eigvecs, names, fitted=today())


def view(model):
    loadings = project_new_assets(model)    # assets added after the fit: loading = corr with scores, flagged
    return dict(
        exposures=net_exposure(weights, loadings),               # Σ w·loading + top drivers
        stress_per_1sigma=pct_move_per_1sigma_factor_day(model), # raw slopes are unreadable
        rolling_betas=rolling(63, betas),
        attribution=factor_return_attribution(model),
        attribution_1d=one_day_attribution(model),
        duplicates=[(a, b) for a, b in pairs(positions_over(0.01))
                    if cosine(loadings[a], loadings[b]) >= 0.95],      # same bet twice
        diversifiers=rank_unheld_watchlist_by_low_corr_to_book(model), # with nearest-holding cosine
        effective_bets=sum(eigvals) ** 2 / sum(eigvals ** 2),          # participation ratio
    )


def factor_return_attribution(model):
    # Factor scores are demeaned, so they cumsum to ~0 and all drift would land in
    # the residual. Add back the factor-mimicking drift constant Σ vᵢ·μᵢ/σᵢ.
    ...


def one_day_attribution(model):
    # Score the latest session on the FITTED eigenvectors (the newest bar usually
    # post-dates the monthly fit), decompose via full-window betas into % and money.
    # Money uses start-of-day covered value, so factors + residual sum exactly to
    # the day's P&L.
    ...

# The whole response is cached 1 h behind a payload-version constant, so a
# shape change can never serve a stale cached payload.
