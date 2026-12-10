"""
01_startup_and_ingest.py: boot sequence + statement ingest.        PSEUDOCODE, not runnable.

Design: the source statements (Excel) live in the repo's data folder, and the
VM auto-deploys with `git pull`. So the app re-imports on boot whenever a
statement's CONTENT changed. No manual reload step.
"""

# ---------------------------------------------------------------- the currency contract
# Write this down before writing any code. It caused five separate bugs.
#
#   position.market_value     NATIVE listing currency, tagged with position.currency
#   position.statement_value  BASE currency, always (the statement's "Total Value" column)
#
#   - never sum market_value across positions without FX conversion
#   - never serve statement_value under a non-base currency tag
#   - one canonical converter: to_base(value, currency, fx_rates)
#   - share count key is `total_qty` everywhere (there is no `quantity`)


def on_startup():
    db.migrate_from_legacy_json_once()

    sync_if_changed(kind="holdings",  file=newest_xlsx(exclude="watchlist"),
                    hash_key="holdings_file_hash", importer=import_holdings)
    sync_if_changed(kind="watchlist", file=WATCHLIST_XLSX,
                    hash_key="etf_file_hash", importer=import_watchlist)

    run_in_background(background_enrichment)   # the frontend polls /api/portfolio/status


def sync_if_changed(kind, file, hash_key, importer):
    digest = sha256(read_bytes(file))
    if digest == db.get_meta(hash_key) and not db.table_empty(kind):
        return "unchanged"
    importer(file)                    # full clear-then-load: removed tickers disappear
    db.set_meta(hash_key, digest)     # /api/upload and /api/reload set it too, so no double import


def background_enrichment():
    global ENRICHING
    ENRICHING = True
    try:
        refresh_fx_rates()                         # see 02: fallback chain, never stamp a default
        enrich_positions(db.load_positions())      # see 02
        enrich_watchlist(db.load_watchlist())
    finally:
        ENRICHING = False


# ---------------------------------------------------------------- uploads

def post_upload(file):
    name = basename(file.filename)                 # path-traversal safe
    save(DATA_DIR / name, file)
    if any(k in name.lower() for k in ("market overview", "etf market", "market etfs")):
        rows = parse_watchlist(DATA_DIR / name)    # routed by FILENAME
        db.save_watchlist(rows)
    else:
        rows = parse_statement(DATA_DIR / name)    # Excel or PDF, see below
        db.replace_positions(rows)
    db.set_meta(hash_key_for(name), sha256(file))
    run_in_background(background_enrichment)


def parse_statement(path):
    if path.suffix in (".xlsx", ".xls"):
        sheet = open_workbook(path)
        header_row = find_header_row(sheet, required=["symbol", "quantity", "value"])
        rows = []
        for r in sheet.rows_after(header_row):
            if is_subtotal_or_blank(r):
                continue
            rows.append(Position(
                symbol=normalize_symbol(r.symbol),         # exchange suffixes, share classes
                description=r.description,
                total_qty=parse_number(r.quantity),        # "(1,234.5)", "1 234,5", "-"
                statement_value=parse_number(r.value),     # BASE currency by contract
                currency=r.currency or infer_currency(r),
                account=r.account,
                asset_class=normalize_asset_class(r)))
        return rows
    if path.suffix == ".pdf":
        return parse_pdf_statement(path)   # pdfplumber tables + layout heuristics per broker
    raise UnsupportedFile(path)
