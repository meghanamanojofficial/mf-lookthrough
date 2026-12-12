"""CLI.

  python run.py                              # real data from portfolio.json (cached under data/)
  python run.py --demo                       # offline, synthetic data
  python scripts/fetch_data.py               # refresh the cached real data

portfolio.json (see the file in the repo root):
{
  "funds": {"Parag Parikh Flexi Cap": {"scheme_code": 122639, "holdings_csv": "data/holdings/...csv",
                                         "amount": 500000, "monthly_sip": 10000, "source": {...}}, ...},
  "benchmark": {"index": "NIFTY 50", "csv": "data/benchmark/nifty50_tri.csv"},
  "start": "2022-01-01"
}
NAVs are read from data/nav/<scheme_code>.csv when present, otherwise fetched live from mfapi.in.
"""
import argparse
import json
import os
import shutil
import subprocess
import webbrowser
import pandas as pd

from mflt import demo, loaders, report

def open_report(path: str) -> None:
    path = os.path.abspath(path)
    if shutil.which("wslpath"):  # running inside WSL: use the Windows browser
        win = subprocess.check_output(["wslpath", "-w", path], text=True).strip()
        subprocess.run(["explorer.exe", win], check=False)
    else:
        webbrowser.open("file://" + path)

def load_cached_navs(funds: dict) -> pd.DataFrame:
    cols = {}
    for name, f in funds.items():
        path = f"data/nav/{f['scheme_code']}.csv"
        cols[name] = loaders.load_series_csv(path, name) if os.path.exists(path) else loaders.load_nav_mfapi(f["scheme_code"])
    return pd.DataFrame(cols).sort_index().ffill()


def load_cached_benchmark(cfg: dict) -> tuple[pd.Series, str]:
    b = cfg.get("benchmark")
    if b and os.path.exists(b["csv"]):
        return loaders.load_series_csv(b["csv"], "Benchmark"), b.get("label", b["index"] + " TRI")
    if b:
        return loaders.load_nifty_tri(b["index"], start=cfg.get("start") or "2015-01-01"), b.get("label", b["index"] + " TRI")
    sym = cfg.get("benchmark_symbol", "^NSEI")  # legacy configs: price index via yfinance
    return loaders.load_benchmark_yf(sym, cfg.get("start")), f"{sym} (price index)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--config", default="portfolio.json")
    ap.add_argument("--out", default="out")
    ap.add_argument("--no-open", action="store_true", help="don't open the report in a browser")
    a = ap.parse_args()

    if a.demo:
        holdings, navs = demo.make_holdings(), demo.make_navs()
        amounts, monthly = demo.amounts(), demo.sips()
        bench = "Benchmark (Nifty 50 TRI, synthetic)"
        start, label = None, bench
    else:
        cfg = json.load(open(a.config))
        funds = cfg["funds"]
        holdings = pd.concat([loaders.load_holdings_csv(v["holdings_csv"]).assign(fund=k) for k, v in funds.items()])
        navs = load_cached_navs(funds)
        bench, start = "Benchmark", cfg.get("start")
        b, label = load_cached_benchmark(cfg)
        navs = navs.join(b.rename(bench), how="inner")
        if start:
            navs = navs[navs.index >= pd.Timestamp(start)]
        amounts = {k: v["amount"] for k, v in funds.items()}
        monthly = {k: v["monthly_sip"] for k, v in funds.items()}

    res = report.run(holdings, amounts, navs, bench, monthly, a.out, start=start, bench_label=label)
    print(res["notes"])
    print(f"\nWrote {a.out}/lookthrough_report.xlsx and .html")
    if not a.no_open:
        open_report(os.path.join(a.out, "lookthrough_report.html"))


if __name__ == "__main__":
    main()
