"""
02_enrichment_and_caching.py: market data, caches, price accuracy.  PSEUDOCODE.

Goals: fast refreshes on a 1 GB VM, few calls to a rate-limited free API, and
prices you can trust, meaning every chart's last close matches the table.
"""

MAX_WORKERS = env_int("PA_MAX_WORKERS", 8)    # capped low on the small VM

# ---------------------------------------------------------------- cache layer

def cache_get(kind, key, ttl):
    hit = MEM[kind].get(key) or db.kv_get(kind, key)        # in-memory front, SQLite behind
    return hit.value if hit and age(hit) < ttl else None

def cache_set(kind, key, value):
    MEM[kind][key] = db.kv_put(kind, key, value, ts=now())

# kinds and TTLs:
#   meta          sector / industry / country / currency      long TTL, negative-cached
#   hist {sym}_3y the SINGLE source of truth for daily bars    24 h, force-refreshed each enrichment
#   perf          returns + indicators                        per-day, invalidated by new bars
#   etf_holdings  look-through constituents                   24 h, empties negative-cached
#   income/options/events/macro/regime/factors/...            each with its own TTL
#
# Rules: missing fields and empty results are cached too (negative caching), so
# unresolvable tickers don't re-hit the network on every refresh. Errors are
# never cached, and an empty frame is never cached for long.


# ---------------------------------------------------------------- enrichment

def enrich_positions(positions):
    symbols = [yahoo_symbol(p) for p in positions if has_market_data(p)]
    series = bulk_prefetch_history(symbols)                 # ONE batched download
    provisional = verify_recent_bars(series)                # see below
    for sym, s in series.items():
        cache_set("hist", f"{sym}_3y", s)
    invalidate("perf", symbols)

    with ThreadPool(MAX_WORKERS) as pool:
        enriched = pool.map(enrich_one, positions)
    db.save_enriched(enriched)
    if provisional:
        schedule_settle_refreshes(max_runs=4, every_minutes=45)


def enrich_one(p):
    meta = cache_get("meta", p.symbol, ttl=days(7)) or fetch_meta(p.symbol)
    #   prefer ticker.fast_info (cheap) over .info (slow, full metadata)
    price = last_close(cache_get("hist", f"{p.symbol}_3y")) or p.statement_price
    return p | meta | {
        "price": price,
        "market_value": price * p.total_qty,               # NATIVE currency
        "performance": returns_and_indicators(p.symbol),   # 1D..3Y, RSI, SMA, MACD (O(N) loops)
    }


# ---------------------------------------------------------------- price accuracy

def verify_recent_bars(series):
    """Yahoo's newest daily candle is often PROVISIONAL for hours after the close:
    null, or a copy of the prior close, then silently revised. Forward-filling
    turns that into a fake 'flat day'. So: never ffill, and verify suspects."""
    newest_by_exchange = max_last_date_per_exchange(series)
    suspects = [s for s, (dates, closes) in series.items()
                if not is_nav_only_fund(s)
                and (last_close_is_fresh_flat(closes)              # same as prior close
                     or lags_exchange_peers(dates, newest_by_exchange[exchange(s)]))]
    patched = {}
    for s, intraday in parallel_map(fetch_5m_intraday_session_closes, suspects[:CAP]):
        new_dates, new_closes, prov_dates = repair_tail(series[s], intraday)
        if prov_dates:
            series[s] = (new_dates, new_closes)
            patched[s] = prov_dates                        # UI shows a "≈ prov" badge
    return patched


def history_for_chart(symbol, horizon):
    base = cache_get("hist", f"{symbol}_3y")
    if horizon in ("1mo", "3mo", "6mo", "1y", "2y"):
        return slice_tail(base, horizon)                   # no fetch, no extra cache entry
    long = cache_get("hist", f"{symbol}_{horizon}", ttl=hours(24)) or download(symbol, horizon)
    return splice(long, base)    # fresh 3y tail on top, re-based at the join
    # => every chart's last close equals the table's price


# ---------------------------------------------------------------- FX

def refresh_fx_rates():
    for pair in ("USDCAD", "SGDCAD"):
        rate = (yf_fast_info(pair) or yf_history_last(pair)
                or central_bank_official_daily(pair)        # keyless official API
                or db.get_meta(f"{pair.lower()}_rate"))     # last persisted value
        if rate:                                           # an empty response NEVER overwrites;
            db.set_meta(f"{pair.lower()}_rate", rate)      # a throttle once stamped a hardcoded
                                                           # default over the real rate
