"""Parse AMC monthly portfolio disclosures (SEBI format) into the standard holdings schema.

Every AMC publishes a monthly Excel file per scheme (or one workbook with a sheet per scheme).
Layouts differ in cosmetics but share SEBI's mandated columns: instrument name, ISIN,
industry/rating, quantity, market value and "% to Net Assets". This parser:

  1. finds the header row (the one with an "ISIN" cell) and the name / industry / % columns,
  2. keeps Indian listed equity shares only (ISIN INE.......01 = equity share security code),
     dropping debt, money market, cash, derivatives and foreign stocks,
  3. merges duplicate ISINs and converts fractional weights (0.0859) to percent (8.59).

`classify` then adds sector and market-cap:
  * mcap:   Large = Nifty 100 constituent, Mid = Nifty Midcap 150, Small = everything else.
            This mirrors SEBI's rank 1-100 / 101-250 / 251+ rule (AMFI's half-yearly list).
  * sector: Nifty 500 industry where the stock is in the Nifty 500, otherwise the AMC's
            AMFI industry mapped to the same NSE sector names.
"""
from __future__ import annotations

import re

import pandas as pd

ISIN_RE = re.compile(r"^INE[0-9A-Z]{4}01[0-9A-Z]{3}$")  # Indian equity shares

# AMFI industry (as written in AMC disclosures) -> NSE broad sector used by Nifty 500
AMFI_TO_NSE = [
    (r"bank|finance|insurance|capital market|fintech|financial", "Financial Services"),
    (r"it ?-|software|it services|it - hardware", "Information Technology"),
    (r"pharma|healthcare|hospital|biotech", "Healthcare"),
    (r"auto|tyre|agricultural, commercial|commercial & construction vehicles", "Automobile and Auto Components"),
    (r"consumer durable", "Consumer Durables"),
    (r"fmcg|household|food|beverage|personal product|tobacco|cigarette|agricultural food", "Fast Moving Consumer Goods"),
    (r"petroleum|oil|gas|consumable fuel", "Oil Gas & Consumable Fuels"),
    (r"power|utilit", "Power"),
    (r"cement", "Construction Materials"),
    (r"construction", "Construction"),
    (r"electrical|industrial|aerospace|defen|capital goods|engineering", "Capital Goods"),
    (r"chemical|fertili|agrochem", "Chemicals"),
    (r"metal|mining|mineral|steel|aluminium", "Metals & Mining"),
    (r"telecom", "Telecommunication"),
    (r"retail|leisure|consumer services|other consumer|e-commerce", "Consumer Services"),
    (r"realty|real estate", "Realty"),
    (r"transport|logistic|commercial services|services", "Services"),
    (r"textile|apparel", "Textiles"),
    (r"media|entertainment|printing|publication", "Media Entertainment & Publication"),
    (r"paper|forest|jute|diversified", "Diversified"),
]


def _norm(x) -> str:
    return re.sub(r"\s+", " ", str(x)).strip().lower()


def clean_name(x: str) -> str:
    """'HDFC Bank Ltd.' / 'HDFC BANK LIMITED' -> 'HDFC Bank' (display only; ISIN is the key)."""
    s = re.sub(r"\s+", " ", str(x)).strip()
    s = re.sub(r"[\s,]*\b(limited|ltd)\.?$", "", s, flags=re.I).strip()
    return s


def _find_cols(raw: pd.DataFrame) -> tuple[int, dict[str, int]]:
    for i in range(min(len(raw), 60)):
        cells = [_norm(v) for v in raw.iloc[i].tolist()]
        if not any(c == "isin" or c.startswith("isin") for c in cells):
            continue
        col = {}
        for j, c in enumerate(cells):
            if c.startswith("isin") and "isin" not in col:
                col["isin"] = j
            elif ("name of" in c or "instrument" in c or "issuer" in c or c == "company") and "name" not in col:
                col["name"] = j
            elif ("industry" in c or "sector" in c) and "industry" not in col:
                col["industry"] = j
            elif "%" in c and ("net asset" in c or "nav" in c or "aum" in c) and "pct" not in col:
                col["pct"] = j
        if {"isin", "name", "pct"} <= col.keys():
            return i, col
    raise ValueError("could not find a SEBI-format header row (ISIN / name / % to net assets)")


def parse_disclosure(path: str, sheet: str | int = 0, fund: str = "") -> pd.DataFrame:
    """Return Indian equity holdings: fund, isin, stock, industry, weight (% of NAV)."""
    raw = pd.read_excel(path, sheet_name=sheet, header=None, engine="openpyxl")
    hdr, col = _find_cols(raw)
    body = raw.iloc[hdr + 1 :]
    isin = body[col["isin"]].astype(str).str.strip().str.upper()
    eq = body[isin.str.match(ISIN_RE)].copy()
    out = pd.DataFrame(
        {
            "isin": eq[col["isin"]].astype(str).str.strip().str.upper(),
            "stock": eq[col["name"]].map(clean_name),
            "industry": eq[col["industry"]].astype(str).str.strip() if "industry" in col else "",
            "weight": pd.to_numeric(eq[col["pct"]], errors="coerce"),
        }
    ).dropna(subset=["weight"])
    out = out.groupby("isin", as_index=False).agg(stock=("stock", "first"), industry=("industry", "first"), weight=("weight", "sum"))
    if out["weight"].sum() <= 1.5:  # stored as fractions of NAV
        out["weight"] *= 100
    if not 40 <= out["weight"].sum() <= 101:
        raise ValueError(f"{fund or path}: Indian equity sums to {out['weight'].sum():.1f}% of NAV, check the sheet")
    out.insert(0, "fund", fund)
    return out.sort_values("weight", ascending=False).reset_index(drop=True)


def _amfi_to_nse(industry: str) -> str:
    s = _norm(industry)
    for pat, sector in AMFI_TO_NSE:
        if re.search(pat, s):
            return sector
    return industry or "Other"


def classify(h: pd.DataFrame, nifty100: pd.DataFrame, midcap150: pd.DataFrame, nifty500: pd.DataFrame) -> pd.DataFrame:
    """Add `sector` and `mcap` columns. Inputs are NSE constituent CSVs (column 'ISIN Code')."""
    large, mid = set(nifty100["ISIN Code"]), set(midcap150["ISIN Code"])
    n500 = nifty500.set_index("ISIN Code")["Industry"].to_dict()
    names = nifty500.set_index("ISIN Code")["Company Name"].map(clean_name).to_dict() if "Company Name" in nifty500 else {}
    h = h.copy()
    h["stock"] = [names.get(i, s) for i, s in zip(h["isin"], h["stock"])]  # one spelling per stock
    h["mcap"] = h["isin"].map(lambda i: "Large" if i in large else "Mid" if i in mid else "Small")
    h["sector"] = [n500.get(i) or _amfi_to_nse(ind) for i, ind in zip(h["isin"], h["industry"])]
    return h
