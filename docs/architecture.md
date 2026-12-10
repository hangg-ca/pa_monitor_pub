# Architecture

## Modules

| Module | Responsibility |
|---|---|
| `main.py` | FastAPI app, middleware (IP allowlist, security headers, gzip), endpoints, startup auto-load, FX cache, PDF report, daily briefing composer |
| `db.py` | The only persistence layer. SQLite with a thread-local connection, `journal_mode=WAL`, `busy_timeout`. Tables for positions, enriched cache, metadata, account snapshots, watchlist, a generic `kv_cache`, digests, wiki pages and the causal snapshot |
| `enricher.py` | yfinance enrichment, the batched history prefetch, provisional-bar verification, technical indicators, recursive look-through, the news pipeline |
| `analytics.py` | Benchmark, attribution, risk, risk budget, income, net worth, signals, covered calls, events, PCA risk |
| `factors.py` | Fama-French 5 + momentum regression |
| `regime.py` | Growth × inflation regime model (two methods, transition odds, VAR forecast, playbook) |
| `macro.py` | Rates + curve, cross-asset tiles, FRED series, economic calendar, macro news, digest store |
| `excel_parser.py` / `parser.py` | Statement parsing (Excel / PDF) and file routing |
| `email_sender.py` | Email API wrapper |
| `static/` | `index.html`, `app.js`, `styles.css`, `sw.js`: vanilla SPA, installable PWA |

## Request flow

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser (PWA)
    participant M as Middleware
    participant A as FastAPI endpoint
    participant C as Cache (memory → SQLite kv)
    participant X as External source

    B->>M: GET /api/analytics/risk_pca
    M->>M: IP allowlist · security headers · gzip
    M->>A: forward
    A->>C: view cache (versioned)?
    alt cache hit
        C-->>A: payload
    else miss
        A->>C: inputs (hist bars, FX, model)
        opt input miss
            A->>X: batched fetch
            X-->>A: data (empty → negative-cache, error → not cached)
        end
        A->>A: compute
        A->>C: store view (only if complete)
    end
    A-->>B: JSON
```

## Caching layers

Clearing one layer without the others causes "stale data" bug reports, so
these are documented together:

| Layer | Key | TTL / invalidation |
|---|---|---|
| Static metadata (sector, country, currency…) | `meta/{sym}` + in-memory front | Long. Missing fields negative-cached |
| Full enriched positions | `enriched_cache` table | Rewritten every enrichment |
| Daily bars | `hist/{sym}_3y`: **the single source of truth** | 24 h, force-refreshed by each background enrichment. Short horizons are sliced from it; 5y/max are spliced onto it |
| Returns + indicators | `perf/{sym}` | Per day, invalidated whenever fresh bars arrive |
| ETF constituents | `etf_holdings/{sym}` | 24 h, empties negative-cached |
| Income / options / events | `income` / `options` / `events` | 7 d / 12 h / 24 h, empties included |
| Macro / regime / factors / PCA views | per kind, each behind a payload-version constant | 3 h – 7 d. Partial views served but never cached |
| News | append-only JSON merged by URL | n/a |
| FX spot | memory (1 h) + persisted metadata | Empty responses never overwrite the persisted rate |
| Digests / wiki / causal | own tables | Replaced or upserted by pushes. Not touched by clear-cache |

`POST /api/clear-cache` clears the SQLite cache tables **and** the in-process
memory caches, so no restart is needed.

## API surface (abridged)

```
Portfolio   GET  /api/portfolio · /api/portfolio/status · /api/market-etfs · /api/lookthrough
            GET  /api/historical/{symbol} · /api/account-summary · /api/accounting · /api/report
            POST /api/portfolio/refresh · /api/upload · /api/reload · /api/clear-cache
Analytics   GET  /api/analytics/{benchmark, attribution, risk, risk_budget, risk_pca, factors,
                                 regime, income, networth, signals, covered_calls, events}
Macro       GET  /api/macro/{markets, news, calendar}
Research    GET/POST /api/macro/digest · GET/POST /api/macro/causal
            POST /api/wiki/snapshot · GET /api/wiki/{index, page/{slug}, search}
News        GET  /api/news[?symbol=] · /api/news/all
Ops         POST /api/briefing/send (localhost cron) · GET /api/ping
```

## Frontend conventions

- **No framework, no build step.** Everything is hand-rolled DOM plus canvas
  charts. Deploying is a `git pull`.
- **Base-currency toggle.** Every displayed value goes through
  `toBase(value, currency)`, because positions arrive in their native currency.
  Weights stay relative to the full book even while a filter is active.
- **Daily P&L convention.** The per-position 1D P&L uses `mv·r/(1+r)` over the
  start-of-day value, so position contributions sum *exactly* to the headline
  day figure.
- **Two cache-busting params.** `app.js?v=N` and `styles.css?v=M` are bumped
  independently, and you bump the one for the file you changed.
- **Full-width "takeover" tabs** (Macro, News, Analytics, Wiki) with hash
  routing (`#wiki/<slug>`), Back/Forward support, and an in-app Back button,
  since an installed PWA has no browser chrome.
- **Accessibility rules** from rolling UX review notes: async buttons use
  `try/finally` for their disabled/label state; collapsibles get
  `aria-expanded`; live text gets `aria-live`; segmented controls get
  `aria-pressed`; interactive table rows get `tabindex="0"` plus Enter/Space
  handlers.

## Deployment

```
GitHub (private) ──push──▶ main
                              │  every 6 h: update_app.sh (pull · pip · restart)
                              ▼
        Free-tier cloud VM (1 GB / 2 vCPU) ── systemd service, memory + nice limits
        └─ reachable ONLY over a private mesh VPN, plus an app-level IP allowlist
             ▲                                   ▲
   phone / laptop (PWA)              agent machine: daily POST of digests,
                                     wiki snapshot, causal snapshot
```

A new statement file that reaches the VM re-imports itself on the next restart,
detected by content hash.

## Testing

Mostly standalone print-style test scripts next to the source, plus offline
fixtures for the tricky parts: provisional-bar repair, Excel parsing edge
cases, regime calibration across historical years
(`test_regime.py --years`). There's no CI. The regime "year map" acts as the
regression suite.
