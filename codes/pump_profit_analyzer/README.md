# Pump Profit Analyzer

Compute top profitable addresses for a Pump.fun token on Solana and label new, daily-active, and high-SOL-balance wallets.

## Setup

1. Python 3.10+
2. Install deps:

```bash
pip install -r /workspace/codes/pump_profit_analyzer/requirements.txt
```

3. Environment (optional but recommended):
- `BIRDEYE_API_KEY`: Birdeye public API key
- `SOLANA_RPC_URL`: Solana RPC endpoint (e.g. `https://api.mainnet-beta.solana.com` or a provider RPC)

You can place them into a `.env` file at repo root or export them in shell.

## Usage

```bash
python /workspace/codes/pump_profit_analyzer/main.py <PUMP_TOKEN_MINT> \
  --days 7 \
  --new-days 2 \
  --high-sol 100 \
  --top 300 \
  --out /workspace/codes/pump_profit_analyzer/output/top_addresses.csv
```

- "new" means first trade within `--new-days` days.
- "daily-active" means traded every day over the last `--days` days.
- "high-sol" if SOL balance >= `--high-sol`.

Output CSV columns: address, realized/unrealized/total PnL, buy/sell/position metrics, first/last trade timestamps, is_new, is_daily_active, sol_balance, is_high_sol.

## Notes

- Trade fetching uses Birdeye `/defi/history_trades` with `address_type=token`. A valid API key is recommended.
- PnL uses FIFO per address. Unrealized PnL uses current token price from Birdeye `/defi/price`.
- SOL balances fetched via `getMultipleAccounts` RPC.