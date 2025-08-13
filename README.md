Pump Tools

This repo contains a small utility to compute the top 300 most profitable wallets for a given Solana token mint, based on Birdeye swap history. It labels wallets that are new (first trade within N days), daily-active (had a trade each day for the past M days), and with high SOL balance.

Assumptions
- Profit is realized PnL in SOL computed from swaps between the token and wSOL using average cost per token.
- New address means first trade on this token within `--new-days` days.
- Daily active means at least one trade per day on this token for the last `--active-days` days.
- High SOL balance threshold defaults to 100 SOL (configurable).

Setup
1. Python 3.9+
2. Install deps:
```
pip install -r requirements.txt
```
3. Set your Birdeye API key:
```
export BIRDEYE_API_KEY=YOUR_KEY
```

Usage
```
python -m pump_tools.pump_top_300 <TOKEN_MINT> --new-days 14 --active-days 7 --high-sol 100
```
Outputs
- CSV and JSON under `/workspace/output/top300_<MINT>.*`

Notes
- If the token trades on pools without wSOL leg or via non-standard routes, those swaps may be ignored.
- If a wallet only buys and never sells, realized PnL can be zero (unrealized gains are not counted).