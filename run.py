"""CLI.

  python run.py --demo                       # offline, synthetic data
  python run.py --config portfolio.json      # real data (see README)

portfolio.json:
{
  "funds": {"Parag Parikh Flexi Cap": {"scheme_code": 122639, "holdings_csv": "data/ppfc.csv",
                                         "amount": 400000, "monthly_sip": 10000}, ...},
  "benchmark_symbol": "^NSEI",
  "start": "2021-01-01"
}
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

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--config")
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
        navs = loaders.load_navs({k: v["scheme_code"] for k, v in funds.items()})
        b = loaders.load_benchmark_yf(cfg.get("benchmark_symbol", "^NSEI"), cfg.get("start"))
        navs = navs.join(b, how="inner")
        bench, start, label = "Benchmark", cfg.get("start"), cfg.get("benchmark_symbol", "^NSEI")
        amounts = {k: v["amount"] for k, v in funds.items()}
        monthly = {k: v["monthly_sip"] for k, v in funds.items()}

    res = report.run(holdings, amounts, navs, bench, monthly, a.out, start=start, bench_label=label)
    print(res["notes"])
    print(f"\nWrote {a.out}/lookthrough_report.xlsx and .html")
    if not a.no_open:
        open_report(os.path.join(a.out, "lookthrough_report.html"))


if __name__ == "__main__":
    main()
