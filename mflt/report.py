"""Builds the Excel workbook + self-contained HTML report, and optional AI commentary."""
from __future__ import annotations

import os

import pandas as pd

from . import analytics as A


def ai_commentary(facts: dict, model: str = "claude-sonnet-4-5") -> str:
    """LLM writes the narrative; it never computes. It only sees numbers already produced by
    analytics.py, and is told to cite only those. Falls back to a rule-based note if no API key."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        return rule_based_commentary(facts)
    import anthropic

    prompt = (
        "You are a portfolio analyst. Using ONLY the facts below (do not invent or recompute numbers), "
        "write 6-8 crisp bullet observations for an investor: concentration, hidden overlap, "
        "sector/market-cap tilts, risk-adjusted performance vs benchmark, and 2 concrete actions "
        "(e.g. which funds look redundant). Flag anything that looks inconsistent.\n\nFACTS:\n"
        + str(facts)
    )
    m = anthropic.Anthropic().messages.create(model=model, max_tokens=900, messages=[{"role": "user", "content": prompt}])
    return m.content[0].text


def rule_based_commentary(f: dict) -> str:
    out = []
    c = f["concentration"]
    out.append(
        f"- {f['n_funds']} funds hold {c['n_unique_stocks']} unique stocks, but the effective number of stocks "
        f"is {c['hhi_effective_n']}. Top 10 stocks are {c['top10_pct']}% of the portfolio."
    )
    out.append(f"- {c['stocks_in_3plus_funds']} stocks are held by 3 or more funds (hidden duplication).")
    p = f["most_overlapping_pair"]
    out.append(f"- Highest overlap: {p[0]} vs {p[1]} at {p[2]}% (min-weight method).")
    out.append(f"- Top sector: {f['top_sector'][0]} at {f['top_sector'][1]}% of the portfolio.")
    out.append(f"- Portfolio XIRR (pooled SIPs): {f['portfolio_xirr']}%.")
    return "\n".join(out)


def build_facts(holdings, amounts, navs, bench, monthly, start, end) -> dict:
    ov = A.overlap_matrix(holdings)
    best = (None, None, -1)
    cols = list(ov.columns)
    for i, a in enumerate(cols):
        for b in cols[i + 1 :]:
            if ov.loc[a, b] > best[2]:
                best = (a, b, float(ov.loc[a, b]))
    sec = A.cut_by(holdings, amounts, "sector")["Portfolio"]
    return {
        "n_funds": len(amounts),
        "concentration": A.concentration(holdings, amounts),
        "most_overlapping_pair": best,
        "top_sector": (sec.index[0], float(sec.iloc[0])),
        "portfolio_xirr": round(100 * A.portfolio_xirr(navs, monthly, start, end), 2),
    }


def run(holdings, amounts, navs, bench, monthly, outdir, start=None, end=None, bench_label=None):
    os.makedirs(outdir, exist_ok=True)
    funds = list(amounts)
    expo = A.combined_exposure(holdings, amounts)
    sector = A.cut_by(holdings, amounts, "sector")
    mcap = A.cut_by(holdings, amounts, "mcap")
    ov = A.overlap_matrix(holdings)
    risk = A.risk_table(navs[funds + [bench]], bench)
    xs = pd.DataFrame(
        {
            "SIP XIRR %": {f: 100 * A.sip_xirr(navs[f], monthly[f], start, end) for f in funds},
        }
    )
    # benchmark SIP of the same monthly amount for like-for-like (avg SIP size)
    avg_sip = sum(monthly.values()) / len(monthly)
    xs.loc[bench, "SIP XIRR %"] = 100 * A.sip_xirr(navs[bench], avg_sip, start, end)
    xs["1Y lumpsum XIRR %"] = {f: 100 * A.lumpsum_xirr(navs[f], 1, navs.index[-1] - pd.DateOffset(years=1), end)
                                for f in funds + [bench]}
    xs["vs benchmark (SIP, pp)"] = xs["SIP XIRR %"] - xs.loc[bench, "SIP XIRR %"]
    xs = xs.round(2)
    conc = pd.Series(A.concentration(holdings, amounts), name="value").to_frame()
    facts = build_facts(holdings, amounts, navs, bench, monthly, start, end)
    notes = ai_commentary(facts)

    xlsx = os.path.join(outdir, "lookthrough_report.xlsx")
    with pd.ExcelWriter(xlsx, engine="openpyxl") as w:
        expo.round(3).to_excel(w, sheet_name="Stock exposure", index=False)
        sector.to_excel(w, sheet_name="Sector")
        mcap.to_excel(w, sheet_name="Market cap")
        ov.to_excel(w, sheet_name="Overlap")
        conc.to_excel(w, sheet_name="Concentration")
        xs.to_excel(w, sheet_name="Returns XIRR")
        risk.to_excel(w, sheet_name="Risk vs benchmark")
        pd.DataFrame({"AI / rule-based commentary": notes.split("\n")}).to_excel(w, sheet_name="Commentary", index=False)

    # HTML
    def sty(df, cmap=None):
        s = df.style.format(precision=2)
        if cmap:
            s = s.background_gradient(cmap=cmap)
        return s.to_html()

    html = f"""<html><head><meta charset='utf-8'><title>MF look-through</title>
<style>body{{font-family:Segoe UI,Arial;margin:30px;max-width:1100px}}table{{border-collapse:collapse;font-size:12px}}
td,th{{border:1px solid #ccc;padding:3px 7px}}h2{{margin-top:32px}}</style></head><body>
<h1>Mutual fund look-through report</h1>
<p><i>Benchmark: {bench_label or bench}. Overlap uses sum of min(weight) on common stocks.</i></p>
<h2>Commentary</h2><pre style='white-space:pre-wrap;font-family:inherit'>{notes}</pre>
<h2>Top 25 stocks across all funds</h2>{sty(expo.head(25)[['stock','sector','mcap','pct_of_portfolio','n_funds']])}
<h2>Sector exposure (% of fund, last col = portfolio)</h2>{sty(sector,'Blues')}
<h2>Market-cap exposure</h2>{sty(mcap,'Blues')}
<h2>Fund overlap % (higher = more duplication)</h2>{sty(ov,'Reds')}
<h2>Returns</h2>{sty(xs)}
<h2>Risk vs benchmark</h2>{sty(risk)}
</body></html>"""
    with open(os.path.join(outdir, "lookthrough_report.html"), "w") as fh:
        fh.write(html)
    return {"expo": expo, "sector": sector, "mcap": mcap, "overlap": ov, "xirr": xs, "risk": risk, "notes": notes}
