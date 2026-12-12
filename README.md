# MF look-through analyzer

Takes N mutual funds and shows what you really own: combined stock-wise exposure, sector / market-cap cuts,
fund-to-fund overlap, XIRR (SIP and lumpsum) and risk vs a benchmark. An LLM does the two jobs it is good at
(parsing messy AMC disclosures, writing the commentary); all numbers come from tested code.

## Run
    pip install -r requirements.txt
    python run.py --demo                    # offline, SYNTHETIC data (fictional funds)
    python run.py --config portfolio.json   # real data
    pytest tests

## Real data
1. NAV: mfapi.in scheme codes (free AMFI-based API).
2. Benchmark: yfinance symbol (e.g. ^NSEI is price index; for a fair comparison use a TRI CSV from NSE).
3. Holdings: download each AMC's monthly portfolio file. Paste the sheet text into
   `loaders.extract_holdings_with_ai(text, fund_name)` and save the result as CSV with columns
   fund,isin,stock,sector,mcap,weight. Extraction fails loudly if weights don't sum to 85-101%.
4. Set ANTHROPIC_API_KEY for AI commentary; otherwise a rule-based summary is used.

## Method notes
- Exposure: each fund's equity weights are rescaled to 100, then weighted by rupees invested.
- Overlap: sum over common stocks of min(weight_A, weight_B).
- Effective N = 1 / sum(p^2) over look-through stock weights.
- XIRR: Brent root-find on dated flows; SIP = first NAV of each month; portfolio XIRR pools all SIPs.
- Risk: annualised (252d) vol, Sharpe/Sortino (rf 6.5%), max drawdown, beta, CAPM alpha, tracking error, IR.

## Limitations
- Holdings are monthly snapshots, so exposure is as of that date, not over the whole return period.
- Demo data is random and means nothing; do not read the demo output as fund performance.
- Debt, cash, derivatives and international holdings are excluded from the equity look-through.
