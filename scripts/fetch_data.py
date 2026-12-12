"""Download every real input listed in portfolio.json and cache it under data/.

    python scripts/fetch_data.py                 # everything
    python scripts/fetch_data.py --skip-raw      # reuse AMC files already in data/raw/

Writes:
  data/nav/<scheme_code>.csv          daily NAV (mfapi.in, AMFI data)
  data/benchmark/nifty50_tri.csv      Nifty 50 Total Return Index (niftyindices.com)
  data/reference/*.csv                Nifty 100 / Midcap 150 / 500 constituents (sector + mcap)
  data/raw/*.xlsx                     AMC monthly portfolio disclosures (git-ignored)
  data/holdings/*.csv                 parsed equity holdings: fund,isin,stock,sector,mcap,weight
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import pandas as pd
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mflt import disclosure, loaders  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36"}
NSE_LISTS = {
    "nifty100": "https://www.niftyindices.com/IndexConstituent/ind_nifty100list.csv",
    "midcap150": "https://www.niftyindices.com/IndexConstituent/ind_niftymidcap150list.csv",
    "nifty500": "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
}


def download(url: str, path: str, tries: int = 4) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=180)
            r.raise_for_status()
            with open(path, "wb") as fh:
                fh.write(r.content)
            return
        except requests.RequestException as e:
            if i == tries - 1:
                raise
            print(f"  retry {url}: {e}")
            time.sleep(2 ** i)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="portfolio.json")
    ap.add_argument("--skip-raw", action="store_true", help="don't re-download AMC files")
    a = ap.parse_args()
    cfg = json.load(open(a.config))

    print("Benchmark: Nifty 50 TRI")
    b = cfg["benchmark"]
    tri = loaders.load_nifty_tri(b["index"], start="2015-01-01")
    loaders.save_series(tri, b["csv"])
    print(f"  {len(tri)} days, {tri.index[0].date()} .. {tri.index[-1].date()}")

    print("NAVs (mfapi.in)")
    for name, f in cfg["funds"].items():
        for i in range(4):
            try:
                nav = loaders.load_nav_mfapi(f["scheme_code"])
                break
            except Exception as e:  # mfapi occasionally returns empty bodies under load
                if i == 3:
                    raise
                time.sleep(2 ** i)
        loaders.save_series(nav, f"data/nav/{f['scheme_code']}.csv")
        print(f"  {name}: {nav.name} ({len(nav)} days, last {nav.index[-1].date()} = {nav.iloc[-1]})")

    print("Reference lists (NSE Indices)")
    ref = cfg["reference"]
    for key, url in NSE_LISTS.items():
        download(url, ref[key])
    refs = {k: pd.read_csv(ref[k]) for k in NSE_LISTS}

    print("Holdings (AMC disclosures)")
    fetched: set[str] = set()  # SBI / Nippon publish one workbook for all schemes: fetch it once
    for name, f in cfg["funds"].items():
        src = f["source"]
        if src["file"] not in fetched and not (a.skip_raw and os.path.exists(src["file"])):
            download(src["url"], src["file"])
        fetched.add(src["file"])
        h = disclosure.parse_disclosure(src["file"], src["sheet"], name)
        h = disclosure.classify(h, refs["nifty100"], refs["midcap150"], refs["nifty500"])
        os.makedirs(os.path.dirname(f["holdings_csv"]), exist_ok=True)
        h[loaders.HOLDING_COLS + ["industry"]].round(4).to_csv(f["holdings_csv"], index=False)
        print(f"  {name}: {len(h)} Indian stocks = {h['weight'].sum():.1f}% of NAV")


if __name__ == "__main__":
    main()
