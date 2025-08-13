# Pump Top 300 Richlist for a Token

Compute the top 300 most profitable addresses for a Solana token mint, and label:
- New addresses (first trade within the last N days)
- Daily-active addresses (traded every day over last D days)
- Wallets with large SOL balance (>= threshold)

## Requirements

- Python 3.9+
- `pip install -r requirements.txt`
- Optional API keys for better data coverage:
  - `BIRDEYE_API_KEY` (recommended)
  - `HELIUS_API_KEY` (optional, used for enhanced queries if you later extend)

For SOL balances we use your `SOLANA_RPC_URL` or default public RPC. Public RPCs can rate-limit; a paid RPC is recommended for large batches.

## Usage

```bash
python pump_top.py \
  --mint fmGLjVuQfBLbWPo5zxc8sSss3ixMW3u3bRP95uG \
  --new-days 14 \
  --active-days 7 \
  --large-sol-threshold 100 \
  --out reports/top300.csv
```

Environment variables:

- `BIRDEYE_API_KEY`
- `SOLANA_RPC_URL` (fallbacks to https://api.mainnet-beta.solana.com if unset)

Notes:
- Realized PnL is computed from trades classified as buy/sell with SOL quote. If you provide `BIRDEYE_API_KEY`, we use their trades API for better coverage.
- "New" is defined as first trade with this mint in the last `--new-days` days.
- "Daily-active" means at least one trade on each day over the last `--active-days` days.
- "Large SOL balance" means current SOL balance >= `--large-sol-threshold` (queried via JSON-RPC `getBalance`).

Output columns:
- rank,address,realized_pnl_sol,num_buys,num_sells,first_trade_at,last_trade_at,is_new,is_daily_active,sol_balance,label