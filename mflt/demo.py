"""SYNTHETIC demo data so the pipeline runs offline. Fund names are fictional.
Stocks are real large caps used only as labels; weights and NAVs are randomly generated
and say nothing about any real fund. Replace with real data via loaders.py."""
from __future__ import annotations

import numpy as np
import pandas as pd

UNIVERSE = [
    # isin-like id, name, sector, mcap
    ("INE040A01034", "HDFC Bank", "Financials", "Large"),
    ("INE090A01021", "ICICI Bank", "Financials", "Large"),
    ("INE002A01018", "Reliance Industries", "Energy", "Large"),
    ("INE009A01021", "Infosys", "IT", "Large"),
    ("INE467B01029", "TCS", "IT", "Large"),
    ("INE154A01025", "ITC", "FMCG", "Large"),
    ("INE669E01016", "Larsen & Toubro", "Industrials", "Large"),
    ("INE238A01034", "Axis Bank", "Financials", "Large"),
    ("INE030A01027", "Hindustan Unilever", "FMCG", "Large"),
    ("INE585B01010", "Maruti Suzuki", "Auto", "Large"),
    ("INE280A01028", "Titan Company", "Consumer Discretionary", "Large"),
    ("INE721A01047", "Shriram Finance", "Financials", "Large"),
    ("INE437A01024", "Apollo Hospitals", "Healthcare", "Large"),
    ("INE018A01030", "Bharti Airtel", "Telecom", "Large"),
    ("INE726G01019", "ICICI Prudential Life", "Financials", "Large"),
    ("INE059A01026", "Cipla", "Healthcare", "Large"),
    ("INE192A01025", "Tata Consumer", "FMCG", "Large"),
    ("INE814H01029", "Polycab India", "Industrials", "Mid"),
    ("INE262H01021", "Persistent Systems", "IT", "Mid"),
    ("INE883A01011", "MRF", "Auto", "Mid"),
    ("INE955V01021", "Voltas", "Consumer Discretionary", "Mid"),
    ("INE176B01034", "Havells", "Industrials", "Mid"),
    ("INE111A01025", "Container Corp", "Industrials", "Mid"),
    ("INE646L01027", "Indigo (InterGlobe)", "Industrials", "Mid"),
    ("INE00H001014", "Suzlon Energy", "Industrials", "Small"),
    ("INE871C01038", "Kaynes Technology", "Industrials", "Small"),
    ("INE371P01015", "Amara Raja", "Auto", "Small"),
    ("INE301A01014", "Blue Star", "Consumer Discretionary", "Small"),
    ("INE02ST01012", "Aether Industries", "Materials", "Small"),
    ("INE0LXG01040", "Syrma SGS", "IT", "Small"),
]

FUNDS = {
    # name: (equity amount in Rs, monthly SIP, tilt over sectors/mcap, n_holdings, annual drift, annual vol)
    "Demo Large Cap A": (400000, 10000, {"Large": 1.0, "Mid": 0.0, "Small": 0.0}, 14, 0.13, 0.15),
    "Demo Large Cap B": (350000, 10000, {"Large": 1.0, "Mid": 0.0, "Small": 0.0}, 15, 0.125, 0.145),
    "Demo Flexi Cap C": (300000, 8000, {"Large": 0.7, "Mid": 0.2, "Small": 0.1}, 20, 0.15, 0.165),
    "Demo Mid Cap D": (250000, 8000, {"Large": 0.1, "Mid": 0.8, "Small": 0.1}, 14, 0.19, 0.20),
    "Demo Small Cap E": (200000, 5000, {"Large": 0.0, "Mid": 0.2, "Small": 0.8}, 12, 0.23, 0.25),
    "Demo Value F": (250000, 6000, {"Large": 0.6, "Mid": 0.3, "Small": 0.1}, 17, 0.145, 0.15),
    "Demo Banking G": (150000, 4000, {"Large": 0.9, "Mid": 0.1, "Small": 0.0}, 10, 0.12, 0.19),
    "Demo Index Nifty H": (500000, 12000, {"Large": 1.0, "Mid": 0.0, "Small": 0.0}, 17, 0.12, 0.14),
    "Demo Focused I": (200000, 5000, {"Large": 0.8, "Mid": 0.2, "Small": 0.0}, 12, 0.14, 0.16),
    "Demo Multi Cap J": (300000, 7000, {"Large": 0.4, "Mid": 0.3, "Small": 0.3}, 22, 0.17, 0.18),
}


def make_holdings(seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    u = pd.DataFrame(UNIVERSE, columns=["isin", "stock", "sector", "mcap"])
    rows = []
    for fund, (_, _, tilt, n, _, _) in FUNDS.items():
        p = u["mcap"].map(tilt).values + 1e-6
        p = p / p.sum()
        idx = rng.choice(len(u), size=min(n, int((p > 1e-3).sum())), replace=False, p=p)
        w = rng.dirichlet(np.ones(len(idx)) * 2.0) * 97.0  # ~3% cash
        for i, wt in zip(idx, w):
            rows.append({"fund": fund, **u.iloc[i].to_dict(), "weight": round(float(wt), 2)})
    return pd.DataFrame(rows)


def make_navs(years: float = 5.0, seed: int = 11) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end="2026-12-10", periods=int(years * 252))
    mkt = rng.normal(0.12 / 252, 0.135 / np.sqrt(252), len(idx))  # common factor -> realistic correlation
    cols = {}
    for fund, (_, _, _, _, mu, sig) in FUNDS.items():
        beta = sig / 0.135 * 0.85
        idio = rng.normal((mu - 0.12 * beta) / 252, sig * 0.5 / np.sqrt(252), len(idx))
        cols[fund] = 100 * np.cumprod(1 + beta * mkt + idio)
    cols["Benchmark (Nifty 50 TRI, synthetic)"] = 100 * np.cumprod(1 + mkt)
    return pd.DataFrame(cols, index=idx)


def amounts() -> dict[str, float]:
    return {f: v[0] for f, v in FUNDS.items()}


def sips() -> dict[str, float]:
    return {f: v[1] for f, v in FUNDS.items()}
