"""
04_news_pipeline.py: per-holding news that is actually about the holding.  PSEUDOCODE.

Why it looks paranoid: a bare-ticker search returns the WRONG company (a
Canadian ETF whose ticker matches a US REIT gets REIT news), quote pages and SEO
spam. Every step below exists because of a real bad headline.
"""

def news_for_portfolio(positions):
    targets = [p for p in positions if is_newsworthy(p.symbol)]   # skip cash, mutual funds, ...
    with ThreadPool(4) as pool:                                   # news endpoints throttle harder
        batches = pool.map(news_for_symbol, targets)
    merged = merge_by_url(load_news_cache(), *batches)            # append-only history
    save_news_cache(merged)
    return bucket_by_time(merged)       # "last hour / today / this week" in the UI


def news_for_symbol(p):
    name = clean_company_name(p.description)         # from the statement, not the ticker
    queries = [f'"{name}"']
    queries.append(f'"TSX:{p.symbol}"' if is_canadian(p) else f"{p.symbol} stock")
    items = []
    for q in queries:
        items += google_news_rss(q)                   # parsed with defusedxml, never raw XML
        if enough(items):
            break
    items += with_one_retry(yahoo_news, p.symbol)
    return [tag(i, p.symbol) for i in items
            if title_is_relevant(i.title, p.symbol, name)
            and i.publisher not in JUNK_PUBLISHERS
            and not JUNK_TITLE_RE.search(i.title)]      # "Stock Price & News", quote pages


def title_is_relevant(title, symbol, name):
    return (decorated_ticker_in(title, symbol)          # "($XYZ)", "XYZ:CA", "(NYSE: XYZ)"
            or (len(symbol) >= 3 and whole_word(symbol, title))
            or (len(symbol) <= 2 and case_sensitive_upper_word(symbol, title))
            or distinctive_name_token_in(title, name))  # not "Group", "Holdings", "Inc"


def normalize_timestamp(pub_date):
    # Store AWARE UTC ("+00:00"). A naive ISO string in JSON is parsed as LOCAL
    # time by browsers, and once made every headline look 8 hours stale. Legacy
    # naive entries are treated as UTC on read, and the frontend appends "Z".
    return parse_rfc2822(pub_date).astimezone(UTC).isoformat()


# GET /api/news?symbol=X filters the merged history down to that symbol.
# (Without that, clicking a row showed the entire 14-day history.)
