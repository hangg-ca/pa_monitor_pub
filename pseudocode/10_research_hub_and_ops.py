"""
10_research_hub_and_ops.py: agent integration, briefing, deployment, security.   PSEUDOCODE.
"""

# ================================================================ research hub (agent → dashboard)
# My AI agent (gt_bot) writes daily digests as markdown in its own wiki. A script
# on the agent's machine parses them and POSTs them over the private network.

def post_digest(items):                       # POST /api/macro/digest
    for it in items:                          # source: x | substack | podcast | email | fedpapers
        key = it.external_id or (it.date, it.source, it.title)
        db.upsert("macro_digest", key, it)    # re-pushes REFRESH summaries, never duplicate


def get_digest(days=None, before=None, day_span=None, q=None, source=None):   # GET /api/macro/digest
    # The archive grows without bound, so there are three modes:
    if q:                                     # search: full history, LIKE, AND across terms
        return db.search_digest(terms(q), source)
    if before:                                # page: WHOLE digest-days, so a day never splits
        return db.digest_days_before(before, day_span, source)
    rows = db.digest_window(days or 14, source, cap=700)
    return drop_partial_oldest_day(rows), next_before_cursor(rows)
    # (an older fixed cap silently cut the oldest day in half)

# Frontend: load 14 days, page older days in as a window scrolls near its end.
# Search results live in a separate pool merged at render time, so clearing
# the search snaps back to the recent window.


def post_wiki_snapshot(pages):                # POST /api/wiki/snapshot
    db.replace_all("wiki_pages", pages)       # entity pages ONLY (companies, themes, people,
    db.set("wiki_meta", exported_at=now())    # tickers, variables), scrubbed before export.
                                              # The agent's family-private wiki never comes here.

def post_causal_snapshot(graph):              # POST /api/macro/causal
    db.replace("causal_snapshot", graph)      # its OWN table, not the generic cache, so
                                              # /api/clear-cache can't blank the panel
# UI: edges are sourced CLAIMS ("corroborated" = 2+ independent voices),
# never presented as facts. Markdown bodies are rendered escape-first, then
# links are injected.


# ================================================================ daily briefing (cron → email)

def send_briefing():                          # POST /api/briefing/send, localhost cron only
    pos = db.load_enriched()
    total = sum(to_base(p.market_value, p.currency, fx) for p in pos)   # FX-converted; a
                                                                        # missing rate once
                                                                        # understated totals
    movers = sorted((p.symbol, p.perf_1d) for p in pos if p.perf_1d is not None)
    gainers = [m for m in reversed(movers) if m[1] > 0][:3]   # sign-aware: on an all-red day
    losers = [m for m in movers if m[1] < 0][:3]              # the least-bad losers aren't "▲"
    html = render(total, gainers, losers,
                  todays_high_impact_releases(), top_market_headlines(5),
                  latest_digests(days=2)[:6],
                  escape=html_escape)                         # every dynamic string escaped
    email_api.send(subject=f"Daily Briefing {today()}", html=html)


# ================================================================ deployment

CRONTAB = """
0 */6 * * *    update_app.sh            # git pull + pip install + systemctl restart
30 3 * * *     backup_db.sh             # SQLite online backup, rotated
30 21 * * 1-5  curl -X POST localhost/api/portfolio/refresh   # after the US close
10 0 * * 2-6   curl -X POST localhost/api/portfolio/refresh   # just before the briefing
30 0 * * *     curl -X POST localhost/api/briefing/send
"""
# Without the refresh crons, prices only update when a client asks.
# Small VM: a worker-count env cap + systemd memory/nice limits keep it responsive.


# ================================================================ security middleware

ALLOWED_IPS = {"127.0.0.1", *PRIVATE_VPN_DEVICE_IPS}

@middleware
def ip_allowlist(request, call_next):
    if request.client.host not in ALLOWED_IPS:
        return Response(status=403)           # gotcha: a new device looks like an "auth bug"
    return call_next(request)

@middleware
def security_headers(request, call_next):
    resp = call_next(request)
    resp.headers.update(CONTENT_SECURITY_POLICY, X_FRAME_OPTIONS_DENY, NOSNIFF, HSTS)
    return resp

# Other rules (from rolling security review notes):
#   - never return str(e) to clients: log it, return a generic 500
#   - sanitize URLs before putting them in href: block javascript:, data:, vbscript:
#   - parse external XML with defusedxml (XXE)
#   - html.escape everything in email templates, and don't shadow the `html` module
#   - uploads: basename() only (path traversal)
