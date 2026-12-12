"""Core maths: look-through exposure, overlap, XIRR, risk vs benchmark.

Holdings schema (long format, one row per fund x stock):
    fund, isin, stock, sector, mcap, weight   (weight = % of fund NAV)
NAV schema: DataFrame indexed by date, one column per fund (and a benchmark column).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import brentq

TRADING_DAYS = 252


# ---------------------------------------------------------------- exposure
def normalise_weights(holdings: pd.DataFrame) -> pd.DataFrame:
    """Rescale each fund's equity weights to sum to 100 (drops cash/debt noise)."""
    h = holdings.copy()
    tot = h.groupby("fund")["weight"].transform("sum")
    h["w"] = h["weight"] / tot
    return h


def combined_exposure(holdings: pd.DataFrame, amounts: dict[str, float]) -> pd.DataFrame:
    """Rupee-weighted look-through: how much of the *total* portfolio sits in each stock."""
    h = normalise_weights(holdings)
    h["amount"] = h["fund"].map(amounts)
    h["rupees"] = h["w"] * h["amount"]
    total = sum(amounts.values())
    # group on ISIN only: AMCs spell names differently ("HDFC Bank Ltd." vs "HDFC Bank Limited")
    g = h.groupby("isin", as_index=False).agg(
        stock=("stock", "first"), sector=("sector", "first"), mcap=("mcap", "first"),
        rupees=("rupees", "sum"), n_funds=("fund", "nunique"),
    )
    g["pct_of_portfolio"] = 100 * g["rupees"] / total
    return g.sort_values("pct_of_portfolio", ascending=False).reset_index(drop=True)


def cut_by(holdings: pd.DataFrame, amounts: dict[str, float], col: str) -> pd.DataFrame:
    """Portfolio exposure by sector / mcap, with a per-fund breakdown (pct of fund)."""
    h = normalise_weights(holdings)
    per_fund = h.pivot_table(index=col, columns="fund", values="w", aggfunc="sum", fill_value=0) * 100
    total = sum(amounts.values())
    w = pd.Series({f: amounts[f] / total for f in per_fund.columns})
    per_fund["Portfolio"] = per_fund[w.index].mul(w, axis=1).sum(axis=1)
    return per_fund.sort_values("Portfolio", ascending=False).round(2)


# ----------------------------------------------------------------- overlap
def overlap_matrix(holdings: pd.DataFrame) -> pd.DataFrame:
    """Pairwise overlap = sum over common stocks of min(weight_a, weight_b), in % points.
    100 = identical portfolios, 0 = no common stock."""
    h = normalise_weights(holdings)
    w = h.pivot_table(index="isin", columns="fund", values="w", aggfunc="sum", fill_value=0)
    funds = list(w.columns)
    m = pd.DataFrame(0.0, index=funds, columns=funds)
    for a in funds:
        for b in funds:
            m.loc[a, b] = np.minimum(w[a], w[b]).sum() * 100
    return m.round(1)


def concentration(holdings: pd.DataFrame, amounts: dict[str, float]) -> dict:
    e = combined_exposure(holdings, amounts)
    p = e["pct_of_portfolio"] / 100
    return {
        "n_unique_stocks": int(len(e)),
        "top10_pct": round(float(e["pct_of_portfolio"].head(10).sum()), 2),
        "hhi_effective_n": round(float(1 / (p**2).sum()), 1),  # effective number of stocks
        "stocks_in_3plus_funds": int((e["n_funds"] >= 3).sum()),
    }


# -------------------------------------------------------------------- XIRR
def xirr(cashflows: list[tuple[pd.Timestamp, float]]) -> float:
    """Annualised IRR for irregular flows. Outflows negative, final value positive."""
    cf = sorted(cashflows, key=lambda x: x[0])
    t0 = cf[0][0]
    t = np.array([(d - t0).days / 365.0 for d, _ in cf])
    v = np.array([x for _, x in cf])
    f = lambda r: np.sum(v / (1 + r) ** t)
    return brentq(f, -0.99, 100.0)


def sip_xirr(nav: pd.Series, monthly: float, start=None, end=None) -> float:
    """XIRR of a monthly SIP (first available NAV in each month) valued at the end date."""
    nav = nav.dropna()
    if start is not None:
        nav = nav[nav.index >= pd.Timestamp(start)]
    if end is not None:
        nav = nav[nav.index <= pd.Timestamp(end)]
    first_of_month = nav.groupby([nav.index.year, nav.index.month]).head(1)
    units = (monthly / first_of_month).sum()
    flows = [(d, -monthly) for d in first_of_month.index]
    flows.append((nav.index[-1], units * nav.iloc[-1]))
    return xirr(flows)


def lumpsum_xirr(nav: pd.Series, amount: float, start=None, end=None) -> float:
    nav = nav.dropna()
    if start is not None:
        nav = nav[nav.index >= pd.Timestamp(start)]
    if end is not None:
        nav = nav[nav.index <= pd.Timestamp(end)]
    flows = [(nav.index[0], -amount), (nav.index[-1], amount * nav.iloc[-1] / nav.iloc[0])]
    return xirr(flows)


def portfolio_xirr(navs: pd.DataFrame, monthly: dict[str, float], start=None, end=None) -> float:
    """XIRR of the whole portfolio: all SIPs pooled into one cash-flow stream."""
    flows: list[tuple[pd.Timestamp, float]] = []
    for f, amt in monthly.items():
        s = navs[f].dropna()
        if start is not None:
            s = s[s.index >= pd.Timestamp(start)]
        if end is not None:
            s = s[s.index <= pd.Timestamp(end)]
        fm = s.groupby([s.index.year, s.index.month]).head(1)
        units = (amt / fm).sum()
        flows += [(d, -amt) for d in fm.index]
        flows.append((s.index[-1], units * s.iloc[-1]))
    # merge final inflows that fall on different last dates into one stream (kept as-is, valid for XIRR)
    return xirr(flows)


# -------------------------------------------------------------------- risk
def risk_table(navs: pd.DataFrame, bench: str, rf: float = 0.065) -> pd.DataFrame:
    """Per-fund risk/return vs benchmark. Uses daily returns, annualised."""
    r = navs.pct_change().dropna(how="all")
    rb = r[bench]
    rows = {}
    for c in navs.columns:
        x = r[c].dropna()
        b = rb.reindex(x.index)
        yrs = (navs[c].dropna().index[-1] - navs[c].dropna().index[0]).days / 365.25
        cagr = (navs[c].dropna().iloc[-1] / navs[c].dropna().iloc[0]) ** (1 / yrs) - 1
        vol = x.std() * np.sqrt(TRADING_DAYS)
        dd = (navs[c] / navs[c].cummax() - 1).min()
        beta = np.cov(x, b)[0, 1] / b.var()
        active = x - b
        te = active.std() * np.sqrt(TRADING_DAYS)
        ds = x[x < rf / TRADING_DAYS]
        dvol = np.sqrt((np.minimum(x - rf / TRADING_DAYS, 0) ** 2).mean()) * np.sqrt(TRADING_DAYS)
        rows[c] = {
            "CAGR %": cagr * 100,
            "Volatility %": vol * 100,
            "Sharpe": (cagr - rf) / vol,
            "Sortino": (cagr - rf) / dvol if dvol > 0 else np.nan,
            "Max drawdown %": dd * 100,
            "Beta": beta,
            "Alpha % (CAPM)": (cagr - (rf + beta * ((navs[bench].dropna().iloc[-1] / navs[bench].dropna().iloc[0]) ** (1 / yrs) - 1 - rf))) * 100,
            "Tracking error %": te * 100,
            "Info ratio": (active.mean() * TRADING_DAYS) / te if te > 0 else np.nan,
        }
    return pd.DataFrame(rows).T.round(2)


def rolling_returns(navs: pd.DataFrame, years: int = 1) -> pd.DataFrame:
    w = int(years * TRADING_DAYS)
    return (navs / navs.shift(w) - 1).dropna(how="all") * 100


def portfolio_nav(navs: pd.DataFrame, amounts: dict[str, float]) -> pd.Series:
    """Rebalanced-daily portfolio index (base 100) using fund weights."""
    tot = sum(amounts.values())
    w = pd.Series({f: a / tot for f, a in amounts.items()})
    r = navs[list(w.index)].pct_change().fillna(0)
    return 100 * (1 + (r * w).sum(axis=1)).cumprod()
