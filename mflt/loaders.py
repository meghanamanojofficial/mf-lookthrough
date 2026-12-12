"""Data loaders.

Live sources (run these on your own machine / any host with internet):
  * NAV history  -> https://api.mfapi.in/mf/<scheme_code>   (free, AMFI-based)
  * Benchmark    -> a TRI CSV (NSE/BSE index site) or yfinance symbol, e.g. ^NSEI
  * Holdings     -> monthly portfolio disclosures published by each AMC (xlsx/pdf).
                    These have no common format, so `extract_holdings_with_ai` uses an LLM
                    to turn the messy sheet into the standard schema.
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
