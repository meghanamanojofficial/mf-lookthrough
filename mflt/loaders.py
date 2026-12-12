"""Data loaders.

Live sources (scripts/fetch_data.py downloads them all and caches them under data/):
  * NAV history  -> https://api.mfapi.in/mf/<scheme_code>   (free, AMFI-based)
  * Benchmark    -> Nifty 50 Total Return Index from niftyindices.com (NSE Indices);
                    a yfinance price symbol such as ^NSEI is kept as a fallback only
  * Holdings     -> monthly portfolio disclosures published by each AMC (xlsx).
                    SEBI-format sheets are parsed by mflt.disclosure; for anything odd,
                    `extract_holdings_with_ai` uses an LLM to map the sheet to the schema.

run.py reads only the cached CSVs, so a report can be rebuilt offline and reproduced exactly.
"""
from __future__ import annotations

import io
import json
import os

import pandas as pd

HOLDING_COLS = ["fund", "isin", "stock", "sector", "mcap", "weight"]


def load_nav_mfapi(scheme_code: int | str) -> pd.Series:
    import requests

    r = requests.get(f"https://api.mfapi.in/mf/{scheme_code}", timeout=30)
    r.raise_for_status()
    j = r.json()
    s = pd.Series(
        {pd.to_datetime(d["date"], format="%d-%m-%Y"): float(d["nav"]) for d in j["data"]},
        name=j["meta"]["scheme_name"],
    ).sort_index()
    return s


def load_navs(codes: dict[str, int | str]) -> pd.DataFrame:
    """codes = {"Display name": scheme_code}"""
    cols = {name: load_nav_mfapi(c) for name, c in codes.items()}
    return pd.DataFrame(cols).sort_index().ffill()


def save_series(s: pd.Series, path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    s.rename_axis("date").rename("value").to_csv(path)


def load_series_csv(path: str, name: str) -> pd.Series:
    s = pd.read_csv(path, parse_dates=["date"], index_col="date")["value"]
    return s.sort_index().rename(name)


def load_nifty_tri(index: str = "NIFTY 50", start: str = "2015-01-01", end: str | None = None) -> pd.Series:
    """Total Return Index history from NSE Indices (niftyindices.com)."""
    import requests

    fmt = lambda d: pd.Timestamp(d).strftime("%d-%b-%Y")
    cinfo = f"{{'name':'{index}','startDate':'{fmt(start)}','endDate':'{fmt(end or pd.Timestamp.today())}','indexName':'{index}'}}"
    r = requests.post(
        "https://www.niftyindices.com/BackPage/getTotalReturnIndexString",
        json={"cinfo": cinfo},
        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.niftyindices.com/reports/historical-data"},
        timeout=120,
    )
    r.raise_for_status()
    j = r.json()
    rows = json.loads(j["d"]) if isinstance(j, dict) else j
    s = pd.Series({pd.to_datetime(x["Date"], format="%d %b %Y"): float(x["TotalReturnsIndex"]) for x in rows})
    return s.sort_index().rename(f"{index} TRI")


def load_benchmark_yf(symbol: str = "^NSEI", start: str | None = None) -> pd.Series:
    import yfinance as yf

    d = yf.download(symbol, start=start, progress=False, auto_adjust=True)["Close"].squeeze()
    d.index = pd.to_datetime(d.index).tz_localize(None)
    return d.rename("Benchmark")


def load_holdings_csv(path: str) -> pd.DataFrame:
    h = pd.read_csv(path)
    missing = set(HOLDING_COLS) - set(h.columns)
    if missing:
        raise ValueError(f"holdings file missing columns: {missing}")
    h["weight"] = pd.to_numeric(h["weight"], errors="coerce")
    return h.dropna(subset=["weight"])[HOLDING_COLS]


def extract_holdings_with_ai(raw_sheet_text: str, fund_name: str, model: str = "claude-sonnet-4-5") -> pd.DataFrame:
    """Turn a raw AMC portfolio-disclosure sheet (pasted as text/CSV) into the standard schema.

    AMC disclosures differ in layout, naming ("HDFC Bank Ltd." vs "HDFC BANK LIMITED"), and
    classification (industry names vs sectors). The model maps each row to:
    isin, stock, sector (broad GICS-like), mcap (Large/Mid/Small per AMFI list), weight (% NAV).
    Rows for cash, TREPS, debt, derivatives margin are dropped. Output is validated:
    weights must sum to 85-101 or we raise, so a bad extraction can't pass silently.
    """
    import anthropic

    client = anthropic.Anthropic()  # needs ANTHROPIC_API_KEY
    prompt = (
        "Convert this mutual fund portfolio disclosure into JSON: a list of objects with keys "
        "isin, stock, sector, mcap (Large|Mid|Small), weight (percent of NAV, number). "
        "Equity holdings only. Merge duplicate ISINs. Return JSON only.\n\n" + raw_sheet_text[:60000]
    )
    msg = client.messages.create(model=model, max_tokens=8000, messages=[{"role": "user", "content": prompt}])
    txt = msg.content[0].text.strip().strip("`")
    txt = txt[4:] if txt.startswith("json") else txt
    h = pd.DataFrame(json.loads(txt))
    h["fund"] = fund_name
    tot = h["weight"].sum()
    if not 85 <= tot <= 101:
        raise ValueError(f"{fund_name}: extracted weights sum to {tot:.1f}%, check the source sheet")
    return h[HOLDING_COLS]
