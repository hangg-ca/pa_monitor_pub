"""
08_factor_regression.py: Fama-French 5 + momentum exposure.          PSEUDOCODE.

"Is my outperformance alpha, or just small-cap value beta?" Regress the
reconstructed portfolio series on the academic factors.
"""

FACTORS = ["Mkt-RF", "SMB", "HML", "RMW", "CMA", "Mom"]


def load_factor_file(name):
    raw = cache_get("factors", name, ttl=days(7)) or download_zip_csv(KEN_FRENCH_URL[name])
    lines = raw.splitlines()
    # Parsing gotchas, all handled:
    start = first_index(lines, lambda i: is_yyyymmdd_row(lines[i + 1]))  # preambles contain
                                                                         # comma-leading lines
    end = first_index(lines[start + 1:], lambda l: not is_data_row(l))   # no blank line before
                                                                         # the copyright footer
    df = read_csv(lines[start:end])
    df = df.drop(columns=[c for c in df if c.startswith("Unnamed")])     # trailing commas create
                                                                         # an all-NaN column that
                                                                         # breaks join().dropna()
    df = df.replace(-99.99, NaN) / 100                                   # French's missing sentinel
    if df.empty:
        raise ParseError                    # NEVER cache an empty frame: it poisons the view for a week
    cache_set("factors", name, raw)
    return df


def regress():
    f = join(load_factor_file("FF5_daily"), load_factor_file("MOM_daily"))
    port_usd = to_usd(portfolio_series())   # factors are USD-based. Files lag ~1–2 months,
    y = (port_usd - f["RF"]).loc[f.index]   # so the window ends where the factor file ends
    X = add_constant(f[FACTORS])
    beta, resid = numpy_ols(X, y)
    return dict(
        betas=beta[1:], t_stats=t_stats(beta, resid, X),
        alpha_annualized=beta[0] * 252, r2=r_squared(y, resid),
        contributions={k: beta[k] * f[k].sum() for k in FACTORS},   # window, % and money
        last_day=last_factor_day_contributions(beta, f))            # "1D" on the file's last day
