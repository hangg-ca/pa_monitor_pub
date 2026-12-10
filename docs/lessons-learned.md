# Lessons learned

Real bugs from building and running this dashboard, and the rule each one left
behind.

## Money and currency

| Bug | Rule |
|---|---|
| Look-through weights, report weights and briefing totals were all wrong in the same way | **Currency contract:** market value is in native currency with a tag, and statement value is always in base currency. Never sum native values without converting. One canonical converter |
| USD positions showed values ×1.38 until enrichment overwrote them | Never serve a base-currency value under a foreign currency tag |
| The briefing total was understated | A missing FX rate defaulted to parity. Every currency in the book needs a real rate |
| A rate-limited FX call stamped a hardcoded default over the real persisted rate | Fallback chain: fast quote → history → official central-bank feed → last persisted value. An empty response never overwrites |
| Per-position daily P&L didn't add up to the headline number | Use one P&L convention everywhere (`mv·r/(1+r)` over start-of-day value) |
| Code read `quantity` and got nothing | Pick one key name (`total_qty`) and document it |

## Market data

| Bug | Rule |
|---|---|
| Fake "flat days" and wrong 1-day returns after the close | The free source's newest daily bar is **provisional** for hours. **Never forward-fill closes.** Check suspicious last bars against intraday data, show a "provisional" badge, and schedule settle refreshes |
| Charts disagreed with the table | One 3-year bar series per symbol is the source of truth. Short horizons are sliced from it, and long horizons are spliced onto it |
| Every refresh re-queried tickers that will never resolve | **Negative caching** for missing metadata, empty holdings, absent option chains |
| One throttled batch wrote week-long "empty" entries and killed a whole model | Empties get short TTLs (hours). Whole-download failures are never cached |
| A parsing glitch cached an empty factor frame and poisoned the view for a week | Never cache an empty result. Never cache a partial view |
| Refreshes were slow | Use `fast_info` instead of `.info`, batched downloads, O(N) rolling sums instead of window `stdev`, vectorized pandas extraction |
| Implied vol from the free option chains was garbage | Covered-call screen by moneyness only, no greeks |
| A numerical routine vanished after a NumPy upgrade (`np.trapz`) | Hand-roll small numerics, or pin and test versions on the server |

## News and time

| Bug | Rule |
|---|---|
| Headlines about the wrong company (a ticker shared with an unrelated US firm) | Search by quoted company name first, use exchange-qualified fallbacks, and run a relevance test on every title |
| SEO "Stock Price & News" pages filled the feed | Publisher and title blocklists |
| Every headline looked 8 hours old in another timezone | Store **timezone-aware UTC**. Treat legacy naive timestamps as UTC on read and in the frontend |
| Clicking a row showed the entire news history | Filter server-side by symbol |
| The digest window silently cut the oldest day in half | Page by whole days, and drop a partial oldest day from a capped window |

## Models

| Bug | Rule |
|---|---|
| The regime model called a 4-year period one endless stagflation | No absolute-level anchors. Include rate-of-change (impulse) terms |
| A sentiment survey pinned the growth axis low for years | Drop inputs with structural breaks. Hard data only |
| "Sophisticated" filters added complexity without signal | Every number traceable by hand. Calibrate against market-felt history and treat contradictions as bugs |
| The "best assets per regime" list was all lottery tickets | Require a hit rate of at least 50% on top of mean return |
| PCA return attribution put all drift into the residual | Add back the factor-mimicking drift constant after demeaning |
| On an all-red day, the briefing showed the least-bad losers as gainers | Sign-aware movers lists |

## Ops and frontend

| Bug | Rule |
|---|---|
| A CSS fix "didn't deploy" for three rounds | Bump the cache-busting param **of the file you changed** (JS and CSS are versioned separately) |
| A new analytics sub-view stayed invisible | It had to be added to the CSS visibility whitelist. Keep a checklist for new views |
| "Old data" after deploying new code and data | A zombie server process was still holding the port. Check the port owner's start time first |
| A new device got 403s that looked like auth bugs | The IP allowlist. Document it next to the middleware |
| `/api/clear-cache` blanked the research panels | Pushed snapshots live in their own tables, outside the generic cache |
| Prices only refreshed when someone opened the app | Cron-driven refreshes after the close and before the morning briefing |

## Security (from rolling review notes)

- Never return `str(e)` to clients. Log it and return a generic error.
- Sanitize URLs before using them in `href` (block `javascript:`, `data:`, `vbscript:`).
- Parse external XML with `defusedxml` (XXE).
- Escape every dynamic value in HTML emails, and don't shadow the `html` module.
- Take only the basename of uploaded file names.
- Keep the app off the public internet entirely: private VPN plus an allowlist.

## Accessibility (from rolling UX review notes)

- Async buttons use `try/finally` to restore their label and enabled state.
- `aria-expanded` on collapsibles, `aria-live` on status text, `aria-pressed`
  plus `role="group"` on segmented controls.
- Interactive `<tr>` rows need `tabindex="0"` and Enter/Space handlers.
- Mobile proxy buttons must update by class, not only by the desktop element's ID.
