# MF look-through analyzer

Takes N mutual funds and shows what you really own: combined stock-wise exposure, sector / market-cap cuts,
fund-to-fund overlap, XIRR (SIP and lumpsum) and risk vs a benchmark. An LLM does the two jobs it is good at
(parsing messy AMC disclosures, writing the commentary); all numbers come from tested code.

## Run
    pip install -r requirements.txt
    python run.py                     # REAL data: the 10 funds in portfolio.json (cached in data/)
    python run.py --demo              # offline, SYNTHETIC data (fictional funds)
    python scripts/fetch_data.py      # re-download all real inputs (NAVs, TRI, AMC disclosures)
    pytest

`run.py` reads only the cached CSVs committed under `data/`, so the report rebuilds offline and
anyone cloning the repo gets the same numbers.

## Real data sources
| Input | Source | Cached as |
|---|---|---|
| Daily NAV, Direct Growth plans | [mfapi.in](https://www.mfapi.in) (AMFI NAV history) | `data/nav/<scheme_code>.csv` |
| Benchmark | Nifty 50 **Total Return** Index, [niftyindices.com](https://www.niftyindices.com) (NSE Indices) | `data/benchmark/nifty50_tri.csv` |
| Stock holdings, 30 Nov 2026 | Each AMC's SEBI monthly portfolio disclosure (PPFAS, Mirae, SBI, Nippon) | `data/holdings/*.csv` |
| Sector, market cap | NSE constituent lists: Nifty 100, Midcap 150, Nifty 500 | `data/reference/*.csv` |

- **Holdings parser** (`mflt/disclosure.py`): finds the SEBI header row (ISIN / instrument / % to net
  assets) in any AMC workbook, keeps Indian listed equity only (ISIN `INE…01…`), merges duplicate
  ISINs, and converts fractional weights to percent. It fails loudly if equity is under 40% of NAV.
  For a non-standard file, `loaders.extract_holdings_with_ai` uses an LLM to do the same mapping.
- **Market cap**: Large = Nifty 100, Mid = Nifty Midcap 150, Small = the rest. This follows SEBI's
  rank 1-100 / 101-250 / 251+ rule; AMFI's own half-yearly list can replace it in `classify`.
- **Sector**: NSE's Nifty 500 industry; stocks outside the Nifty 500 have their AMFI industry
  mapped to the same NSE sector names. Stocks are keyed by ISIN, so "HDFC Bank Ltd." and
  "HDFC BANK LIMITED" count as one stock.
- Set ANTHROPIC_API_KEY for AI commentary; otherwise a rule-based summary is used.

## Results: illustrative 10-fund portfolio (real data)
Ten popular Direct Growth funds from four AMCs, Rs 32.5 lakh invested plus Rs 70,000/month of SIPs
(the rupee amounts are illustrative; every NAV, index value and holding is real). SIPs from
Jan 2022 to 10 Dec 2026; holdings as of 30 Nov 2026.

**What you really own**
- 471 different stocks, but an **effective number of stocks of 51**: the top 10 stocks are 36% of the money.
- **HDFC Bank is in 9 of 10 funds** (8.1% of the portfolio); ICICI Bank is in 8 (6.4%). 98 stocks sit in 3+ funds.
- Financial Services is 34% of the portfolio; Large caps are 69%, Mid 16%, Small 15%.

**Hidden overlap**
- Mirae Asset Large Cap overlaps **73%** with the Nifty 50 index fund, and Nippon India Large Cap 62%:
  for the large-cap sleeve you are largely paying active fees for the index.
- The two small-cap funds overlap only 10% with each other, so they do diversify.

**Returns and risk vs Nifty 50 TRI** (Jan 2022 - Dec 2026)
| Fund | SIP XIRR % | CAGR % | Volatility % | Max drawdown % | Beta | Alpha % |
|---|---|---|---|---|---|---|
| Nippon India Growth Mid Cap | 17.3 | 17.9 | 16.0 | -19.9 | 0.94 | 8.9 |
| Nippon India Small Cap | 15.6 | 16.7 | 16.2 | -24.2 | 0.88 | 7.8 |
| Nippon India Large Cap | 13.3 | 14.8 | 14.0 | -15.4 | 0.98 | 5.7 |
| Parag Parikh Flexi Cap | 13.1 | 12.3 | 11.3 | -17.5 | 0.69 | 3.9 |
| Mirae Asset Large & Midcap | 12.7 | 11.5 | 14.4 | -19.5 | 0.95 | 2.4 |
| SBI Small Cap | 11.9 | 12.7 | 13.7 | -22.4 | 0.70 | 4.3 |
| SBI Contra | 11.7 | 14.5 | 12.5 | -15.8 | 0.82 | 5.8 |
| SBI Large Cap | 10.8 | 10.7 | 13.0 | -15.5 | 0.91 | 1.7 |
| Mirae Asset Large Cap | 10.4 | 9.4 | 13.6 | -16.4 | 0.96 | 0.3 |
| Nippon India Index Nifty 50 | 9.0 | 9.0 | 13.8 | -15.9 | 1.00 | -0.2 |
| **Nifty 50 TRI** | 9.2 | 9.2 | 13.9 | -15.8 | 1.00 | 0.0 |

- Pooled portfolio SIP XIRR: **12.3%** vs 9.2% for the same SIPs in the Nifty 50 TRI.
- The index fund trails the TRI by about 0.2 pp a year: its expense ratio, which also confirms
  the benchmark is the total-return series, not the price index.
- Mirae Asset Large Cap has 73% overlap with the index fund, beta 0.96 and alpha of only 0.3%:
  the clearest candidate to consolidate into the index fund.

Past returns over one five-year window; not investment advice.

## Method notes
- Exposure: each fund's equity weights are rescaled to 100, then weighted by rupees invested.
- Overlap: sum over common stocks of min(weight_A, weight_B).
- Effective N = 1 / sum(p^2) over look-through stock weights.
- XIRR: Brent root-find on dated flows; SIP = first NAV of each month; portfolio XIRR pools all SIPs.
- Risk: annualised (252d) vol, Sharpe/Sortino (rf 6.5%), max drawdown, beta, CAPM alpha, tracking error, IR.

## Limitations
- Holdings are monthly snapshots, so exposure is as of that date, not over the whole return period.
- Demo data is random and means nothing; do not read the demo output as fund performance.
- The real portfolio's rupee amounts are illustrative, so the exposure mix reflects those sizes.
- Holdings cover four AMCs that publish plain Excel files (PPFAS, Mirae, SBI, Nippon). HDFC, ICICI,
  Kotak, Axis and UTI serve theirs behind bot protection, so they need a manual download into
  `data/raw/` plus a `source` entry in portfolio.json.
- Debt, cash, derivatives and international holdings are excluded from the equity look-through.
