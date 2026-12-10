# Analytics methodology

These are descriptive tools for understanding a book. None of them produces
recommendations or position sizes. Every number is meant to be traceable by
hand, so the code uses plain numpy/pandas, no black-box libraries.

## 1. Portfolio series & benchmark

**Reconstruction.** Brokers don't provide a clean daily NAV, so the app rebuilds
one. It takes today's positions, converts each price history into base currency
with a daily FX *series* (not today's spot), and computes a **frozen-weight,
daily-rebalanced** return series. Cash and funds without price history are
excluded, and the covered share of the book is shown next to every result.

**Benchmark.** A policy portfolio, 80% SPY / 20% AGG by default and overridable
from config.

| Metric | Definition |
|---|---|
| CAGR, vol | annualized from daily returns |
| Sharpe | (mean daily return − risk-free) / σ × √252, with risk-free = mean 3-month T-bill (FRED DTB3) over the window. Falls back to return/vol if FRED is unavailable |
| Beta | cov(port, bench) / var(bench) |
| Tracking error | σ(port − bench) × √252 |
| Up / down capture | mean portfolio return on up (down) benchmark days ÷ mean benchmark return on those days |
| Drawdown | running peak-to-trough curve |

**Attribution.** Contribution to return (weight × return) grouped by asset
class, sector, region or account, shown next to the benchmark.

## 2. Risk & risk budget

- **Contribution to risk:** `CTRᵢ = wᵢ (Σw)ᵢ / wᵀΣw`, which sums to 100%.
- **1-day VaR (95%):** parametric, `1.645 × σ_daily × covered value`.
- **Effective positions:** `1 / Σwᵢ²` (inverse Herfindahl).
- **Stress tests:** linear and clearly labeled as approximations. Equities −10%
  goes through portfolio beta, rates +100bp through effective durations of the
  fixed-income sleeve, oil +20% through a regression beta, and a +5% move in the
  base currency against foreign-currency assets.
- **Risk budget:** capital share versus risk share per position and per bucket
  (asset class, sector, currency). It raises informational flags (one position
  ≥ 25% of risk, top-3 ≥ 50%, a position taking ≥ 2× its capital share) and
  **deliberately enforces no caps**.

## 3. Signals

Six votes in {−1, 0, +1} sum to a score in [−6, +6]:

| Component | +1 | −1 |
|---|---|---|
| RSI(14) | < 30 | > 70 |
| RSI divergence | price lower low, RSI higher low | price higher high, RSI lower high |
| Bollinger %B | < 0 | > 1 |
| 200-DMA stretch (z of residual from 200-DMA) | ≤ −2σ | ≥ +2.5σ |
| Trend | price and 50-DMA both above the 200-DMA | both below |
| 12-1 momentum (12-month return excluding the last month) | top quartile *within its universe* | bottom quartile |

Badges: ≥ +3 Strong Buy · +2 Buy · −1…+1 Neutral · −2 Sell · ≤ −3 Strong Sell.
Holdings and the ETF watchlist are ranked for momentum separately. A symbol
needs at least ~260 trading days of history to be scored.

## 4. PCA risk

- Correlation-matrix PCA (`numpy.linalg.eigh`) on 1 year of daily base-currency
  returns, **refit monthly**. Assets added after the fit are projected
  (loading = correlation with the factor scores) and flagged.
- **Naming:** each component takes the name of the market proxy it correlates
  with most (US equity, duration, credit spread, growth vs market, USD/CAD,
  gold, oil, crypto). Assignment is greedy and unique, with |corr| ≥ 0.25 required,
  otherwise it's called "Statistical #k". Signs are flipped so each factor moves
  *with* its proxy.
- **Stress** is expressed as % portfolio move per 1σ factor day. Raw slopes
  are unreadable, and score variance equals the eigenvalue.
- **Return attribution:** factor scores are demeaned, so the factor-mimicking
  drift `Σ vᵢμᵢ/σᵢ` is added back. Otherwise all the drift lands in the residual.
- **1-day attribution:** the latest session is scored on the fitted
  eigenvectors. Money amounts use start-of-day covered value, so factors plus
  residual equal the day's P&L exactly.
- **Duplicate exposures:** pairs of ≥ 1% positions whose loading vectors have
  cosine ≥ 0.95.
- **Diversifier candidates:** ETFs on the watchlist that aren't held, ranked by
  lowest |corr| to the book, each shown with its cosine to the closest holding.
- **Effective bets:** the eigenvalue participation ratio `(Σλ)² / Σλ²`, with
  monthly history.

## 5. Factor regression

- Daily Fama-French 5 factors + momentum from the Ken French data library
  (cached 7 days). The files lag 1–2 months, so the window ends where the file
  ends.
- The portfolio series is converted to USD and regressed with plain OLS:
  `r_p − RF = α + Σ βₖ Fₖ + ε`.
- Output: betas, t-stats, annualized alpha, R², and per-factor return
  contributions for the window and for the last day in the file, in % and in
  money.

## 6. Regime model

A two-axis model of the US cycle in the investment-clock tradition:

| | Inflation ≥ 0 | Inflation < 0 |
|---|---|---|
| **Growth ≥ 0** | Reflation | Goldilocks |
| **Growth < 0** | Stagflation | Deflation |

**Method A, hard macro data.** Growth is a composite of z-scores organized by
the H.O.P.E. sequence (Housing, new Orders, Profits, Employment, plus an
Activity block of industrial production and real retail sales). Inflation
combines headline and core CPI year-over-year *and their 6-month impulse*, PPI,
and 10-year breakevens. Each series is z-scored against its trailing 10 years,
clipped at ±3, and smoothed with a 3-month EMA (the only smoothing anywhere).

**Method B, asset prices.** Environment axes in the spirit of All-Weather,
built from 3-month returns (trailing z):
`G = equities + credit (HY−IG duration-matched) + commodities − duration`,
`I = breakevens (TIPS−nominal) + commodities + gold − duration`. This method
reads what markets are *repricing*. In 2022 it showed stagflation while hard
data still said "hot economy".

**For each method:**
- **Transition odds:** empirical 3-months-ahead frequencies conditioned on the
  current regime and on the 3-month score drift, shrunk toward the
  unconditional row (k = 24).
- **VAR(3) forecast** on the two scores. The companion-form forecast covariance
  gives bivariate-normal quadrant probabilities, with a 6-month path drawn on
  the quadrant chart.
- **Asset playbook:** annualized returns per regime for holdings and the
  watchlist. These are descriptive, not tradable. "Next picks" require a hit
  rate of at least 50%.

**Cross-check:** the last 3 months of a cross-asset basket compared with each
regime's historical fingerprint (cosine similarity → softmax).

**Calibration:** a year map of market-felt history (1974/1980 stagflation, 90s
goldilocks, 2009 deflation, 2021 reflation, 2022 split by method) serves as
the regression test. Rejected along the way: sentiment surveys (one is
structurally depressed post-2021 and pinned the growth axis), absolute
inflation anchors (one froze 2022-26 into a single stagflation), and HMM/Kalman
filters (complexity without signal).
