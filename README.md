# pa_monitor: a personal portfolio terminal

A self-hosted, terminal-style investment dashboard for running a personal
book. It loads holdings from broker statements, enriches them with live market
data, and adds what you'd expect from an institutional portfolio system:
benchmark-relative analytics, risk decomposition, factor and regime models, a
cross-asset macro monitor, and a news & research hub fed by my own AI research
agent.

> **This is a showcase repo.** It covers the architecture, main processes,
> analytics methodology and lessons learned. The code here is **high-level
> pseudocode, not the production source.** The real app holds my actual
> portfolio data, so that repo stays private. Copy the *patterns*.
>
> Companion project: [gt_bot_pub](https://github.com/hangg-ca/gt_bot_pub), the
> Claude Code agent that feeds this dashboard's research hub and knowledge base.

---

## What it does

| Area | What you get |
|---|---|
| **Statement ingest** | Excel and PDF broker statements, multiple brokers and accounts, multi-currency. Re-imports automatically when the source file changes |
| **Live enrichment** | Prices, sector, region and currency from Yahoo Finance, with statement fallback. Parallel batched fetches and layered SQLite caching |
| **Holdings views** | Grouped by asset class / sector / region / account, a base-currency toggle, quick filter, and multi-horizon returns (1D → 3Y) |
| **Look-through** | Recursive ETF decomposition (ETFs that hold ETFs, up to 3 levels) into the underlying stocks, with "held via" chains |
| **Benchmark & attribution** | The portfolio rebuilt as a daily series versus a policy benchmark (default 80/20 SPY/AGG): CAGR, vol, Sharpe (real risk-free rate), beta, tracking error, capture ratios, contribution by bucket |
| **Risk** | Contribution to risk, correlation matrix, 1-day VaR, linear stress tests, capital-vs-risk budget |
| **PCA risk** | Statistical factors named after real market proxies, factor return attribution, rolling betas, duplicate exposures, diversifier candidates, "effective bets" |
| **Factor regression** | Fama-French 5 + momentum betas, t-stats, alpha, R², and per-factor return contributions |
| **Regime model** | Growth × inflation quadrants from two independent methods (hard macro data versus asset prices), transition odds, a VAR forecast, and a per-regime asset playbook |
| **Signals** | A transparent, rule-based technical scan (6 votes → score) across holdings and an ETF watchlist |
| **Income & options** | Trailing-12-month dividend projection and payout calendar. Covered-call quotes for ETF positions |
| **Macro monitor** | Treasury curve + spreads (official FRED data first), cross-asset tiles, FRED economic series, economic calendar, topic-tagged macro news |
| **Research hub** | Headlines plus daily X / Substack / podcast / email / Fed-research digests pushed by my AI agent, with paging and full-history search |
| **Knowledge base** | A browsable investment wiki (companies, themes, people, variables) and a **causal map** of sourced claims, both exported from the agent |
| **Deep dive** | Technical charts (RSI, SMA/EMA, Bollinger, MACD) with signal markers |
| **Reports & briefing** | Dark-theme PDF report, plus a daily morning briefing email (totals, movers, today's releases, headlines, digest highlights) |
| **UX** | `Ctrl+K` command palette, installable PWA, keyboard-accessible tables, terminal-style dark theme |

## Architecture

```mermaid
flowchart LR
    subgraph SRC[Sources]
        XLS[Broker statements<br/>Excel / PDF]
        YF[Yahoo Finance<br/>prices · meta · options · calendar]
        FRED[FRED · Bank of Canada<br/>Ken French library]
        NEWS[Google News RSS<br/>econ calendar feed]
        BOT[gt_bot agent<br/>digests · wiki · causal graph]
    end

    subgraph VM[Cloud VM, free tier, private network only]
        API[FastAPI app<br/>middleware: IP allowlist · security headers · gzip]
        PARSE[Parsers]
        ENR[Enricher<br/>parallel + batched]
        ANA[Analytics engines<br/>benchmark · risk · PCA · factors<br/>regime · signals · income]
        MAC[Macro + research hub]
        DB[(SQLite, WAL<br/>positions · caches · snapshots<br/>digests · wiki · causal)]
        CRON[cron<br/>auto-update · refresh · briefing · backup]
    end

    UI[Browser / PWA<br/>vanilla JS, no build step]
    MAIL[Email API]

    XLS --> PARSE --> DB
    YF --> ENR --> DB
    FRED & NEWS --> MAC --> DB
    BOT -- POST over private network --> API
    DB <--> ANA
    API <--> PARSE & ENR & ANA & MAC
    UI <--> API
    CRON --> API
    API --> MAIL
```

Key properties:

- **One FastAPI app, one SQLite file.** Every piece of persistence goes through
  one DB layer: a thread-local connection, WAL mode and a busy timeout, because
  enrichment threads write concurrently.
- **Cache-first.** Every external call sits behind a `(kind, key) → JSON`
  cache with its own TTL. Empty results are negative-cached, so dead tickers
  don't re-hit the network on every refresh.
- **No build step on the frontend.** Plain HTML/JS/CSS, hand-rolled DOM and
  canvas charts. It deploys with a `git pull`.
- **Private by network, not by password.** Reachable only over a private mesh
  VPN, plus an IP allowlist middleware as a second gate.

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| Backend | **Python, FastAPI, uvicorn** | Fast to build, async endpoints, easy background tasks |
| Market data | **yfinance** (batched `download`, `fast_info`, option chains, calendars) | Free, broad coverage. Its quirks are handled in code (see lessons) |
| Macro data | **FRED** (keyless CSV endpoint), Bank of Canada Valet, Ken French data library, an economic-calendar JSON feed | Official sources first, market proxies as fallback |
| Numerics | **pandas, numpy** (OLS, `eigh` PCA, VAR, all hand-rolled; no sklearn/scipy) | Small deploy footprint on a 1 GB VM. Every number traceable by hand |
| Parsing | openpyxl, pdfplumber, BeautifulSoup, **defusedxml** | Statements in whatever format the broker sends. Safe XML parsing |
| Storage | **SQLite** (WAL, thread-local connections, generic kv cache table) | Zero ops, one file to back up |
| Frontend | **Vanilla JS / HTML / CSS**, canvas charts, service worker (PWA) | No framework, no bundler, nothing to rot |
| Reports | ReportLab (PDF), an email API (briefing) | Shareable snapshots |
| Hosting | Free-tier cloud VM + systemd + cron, private mesh VPN | ~$0/month, always on, phone-accessible |
| Delivery | GitHub → VM pulls every 6 h (pull + pip + restart) | Push to `main` and it deploys itself |
| Research feed | My [gt_bot](https://github.com/hangg-ca/gt_bot_pub) agent pushes digests, wiki and causal graph snapshots daily | The dashboard shows numbers, and the agent explains them |

## Main processes

### 1. Startup and ingest → [`pseudocode/01_startup_and_ingest.py`](pseudocode/01_startup_and_ingest.py)
On boot: migrate any legacy JSON, then **re-import statements whose SHA-256
changed**, so a `git pull` with a new statement auto-applies. Then a background
thread refreshes FX and enriches every position. Uploads are routed by
filename (holdings versus watchlist).

### 2. Enrichment and price accuracy → [`pseudocode/02_enrichment_and_caching.py`](pseudocode/02_enrichment_and_caching.py)
One batched 3-year history download feeds every chart horizon. Positions
enrich in parallel. A **provisional-bar guard** cross-checks a suspicious newest
daily candle against intraday data, because Yahoo's latest bar is often a
placeholder for hours after the close. While any bar is provisional, settle
refreshes are scheduled.

### 3. Look-through → [`pseudocode/03_lookthrough.py`](pseudocode/03_lookthrough.py)
ETFs are decomposed recursively (up to 3 levels, cycle-safe), and child funds
are probed only when they look like funds.

### 4. News relevance → [`pseudocode/04_news_pipeline.py`](pseudocode/04_news_pipeline.py)
Bare-ticker searches return wrong-company hits and SEO spam. The pipeline
searches by quoted company name, uses exchange-qualified fallbacks, and runs
every headline through a relevance test plus junk filters.

### 5. Analytics engines
| Engine | Pseudocode | Method doc |
|---|---|---|
| Portfolio series, benchmark, attribution, risk, risk budget | [`05_portfolio_analytics.py`](pseudocode/05_portfolio_analytics.py) | [`docs/analytics-methods.md`](docs/analytics-methods.md#1-portfolio-series--benchmark) |
| Signals | [`06_signals.py`](pseudocode/06_signals.py) | [§ Signals](docs/analytics-methods.md#3-signals) |
| PCA risk | [`07_pca_risk.py`](pseudocode/07_pca_risk.py) | [§ PCA](docs/analytics-methods.md#4-pca-risk) |
| Fama-French factors | [`08_factor_regression.py`](pseudocode/08_factor_regression.py) | [§ Factors](docs/analytics-methods.md#5-factor-regression) |
| Growth × inflation regime | [`09_regime_model.py`](pseudocode/09_regime_model.py) | [§ Regime](docs/analytics-methods.md#6-regime-model) |

### 6. Research hub, knowledge base and daily ops → [`pseudocode/10_research_hub_and_ops.py`](pseudocode/10_research_hub_and_ops.py)
The agent pushes digests (upserted, so re-pushes refresh them), a full wiki
snapshot and a causal graph snapshot. Cron handles auto-deploys, post-close
price refreshes, the morning briefing email and nightly DB backups.

```
cron on the VM (UTC)
 ├─ every 6 h          git pull + pip install + restart (auto-deploy)
 ├─ Mon–Fri post-close POST /api/portfolio/refresh
 ├─ before briefing    POST /api/portfolio/refresh
 ├─ daily              POST /api/briefing/send   → email
 └─ nightly            SQLite backup
agent machine (daily)  push digests + wiki snapshot + causal snapshot over the private network
```

## Repo layout (this showcase)

```
pa_monitor_pub/
├── README.md
├── docs/
│   ├── architecture.md          ← modules, caching layers, API surface, deployment
│   ├── analytics-methods.md     ← the quant methodology behind each engine
│   └── lessons-learned.md       ← bugs that shaped the design
└── pseudocode/                  ← high-level, Python-flavored, NOT runnable
    ├── 01_startup_and_ingest.py
    ├── 02_enrichment_and_caching.py
    ├── 03_lookthrough.py
    ├── 04_news_pipeline.py
    ├── 05_portfolio_analytics.py
    ├── 06_signals.py
    ├── 07_pca_risk.py
    ├── 08_factor_regression.py
    ├── 09_regime_model.py
    └── 10_research_hub_and_ops.py
```

The real (private) repo, for reference:

```
pa_monitor/
├── py/
│   ├── main.py          FastAPI app, middleware, endpoints, PDF report, briefing
│   ├── db.py            SQLite layer (all persistence)
│   ├── enricher.py      yfinance enrichment, history, look-through, news
│   ├── analytics.py     benchmark, attribution, risk, budget, income, signals, options, events
│   ├── factors.py       Fama-French regression
│   ├── regime.py        growth × inflation regime model
│   ├── macro.py         rates, FRED, calendar, macro news, digests
│   ├── excel_parser.py / parser.py   statement parsing + routing
│   ├── email_sender.py  email API wrapper
│   └── static/          index.html · app.js · styles.css · sw.js (PWA)
├── scripts/             VM auto-update, DB backup, agent digest push
└── docs/                methodology docs (signals, regime), hosting guides
```

## Build your own: suggested order

1. **Holdings table first.** Parse one statement into SQLite and render it.
   Settle the currency convention on day one (see lessons).
2. **Enrichment behind a cache.** A batched history download, parallel
   metadata, and negative caching.
3. **Charts from a single history series**, sliced per horizon, so every chart
   agrees with the table.
4. **Benchmark reconstruction**, then attribution and risk on top of the same
   series.
5. **Macro tab**, using official sources first.
6. **Host it privately**: free VM, private VPN, IP allowlist, cron-driven
   auto-deploy.
7. **Advanced engines** (PCA, factors, regime) once the plumbing is boring.
8. **Plug in an agent** for research digests and a knowledge base. See
   [gt_bot_pub](https://github.com/hangg-ca/gt_bot_pub).

## Top lessons (full list in [`docs/lessons-learned.md`](docs/lessons-learned.md))

- **Write down a currency contract.** Mixing native-currency market values with
  base-currency statement values caused five separate bugs.
- **Never forward-fill closes.** The newest daily bar from a free data source
  can be provisional for hours. Verify it, mark it, and refresh until it settles.
- **Negative-cache everything, briefly.** Empty results must be cached, or dead
  tickers hammer the API. But a throttled batch cached for a week once killed a
  whole model, so empties get short TTLs and errors are never cached.
- **Calibrate models against felt history.** If the regime model calls a period
  something markets clearly didn't experience, the model is wrong.
- **Store datetimes timezone-aware.** One naive UTC timestamp made every
  headline look 8 hours stale in another timezone.
- **Bump the cache-busting version of the file you changed.** A CSS fix shipped
  behind an unchanged version param looks "not deployed" to every browser.

## Notes

- No holdings, account data, credentials, IPs or production code are included.
- Not investment advice. Signals and models are descriptive tools, with no
  position sizing and no recommendations.
- Data sources have their own terms of use. Check them before you build on
  them.
- License: [CC BY-NC 4.0](LICENSE). Learn from and adapt it for non-commercial
  use with credit and a link back. Commercial use needs written permission.
