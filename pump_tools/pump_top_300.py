import argparse
import csv
import json
import os
from datetime import datetime, timezone, timedelta
from typing import Dict, List

from tqdm import tqdm

from pump_tools.birdeye_client import BirdeyeClient, BirdeyeAuthError
from pump_tools.solana_rpc import SolanaRPC
from pump_tools.pnl import process_swaps_for_wallets, is_daily_active, WalletStats, WSOL_MINT


def format_ts(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S %Z")


def main():
    parser = argparse.ArgumentParser(description="Compute top 300 most profitable wallets for a token mint on Solana using Birdeye swaps.")
    parser.add_argument("mint", help="Token mint address")
    parser.add_argument("--new-days", type=int, default=14, help="Threshold in days for labeling 'new address' based on first trade of this token")
    parser.add_argument("--active-days", type=int, default=7, help="Consecutive days to consider 'daily active' for this token")
    parser.add_argument("--high-sol", type=float, default=100.0, help="SOL threshold to mark 'high SOL balance'")
    parser.add_argument("--limit-pages", type=int, default=None, help="Limit pages of Birdeye swaps to fetch (for debugging)")
    parser.add_argument("--out-dir", default="/workspace/output", help="Directory to write outputs")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)

    rpc = SolanaRPC()

    try:
        be = BirdeyeClient()
    except BirdeyeAuthError as e:
        print("ERROR:", e)
        print("Set env var BIRDEYE_API_KEY=<your_key> and re-run.")
        return 2

    # Fetch token decimals
    try:
        token_decimals = rpc.get_mint_decimals(args.mint)
    except Exception:
        token_decimals = 6

    # Fetch swaps
    swaps = []
    print("Fetching swaps from Birdeye...")
    for swap in tqdm(be.iter_token_swaps(args.mint, limit_per_page=1000, max_pages=args.limit_pages)):
        swaps.append(swap)

    if not swaps:
        print("No swaps found. Exiting.")
        return 0

    # Compute per-wallet stats
    wallets: Dict[str, WalletStats] = process_swaps_for_wallets(swaps, token_mint=args.mint, token_decimals=token_decimals)

    # Rank by realized PnL (SOL)
    ranked = sorted(wallets.items(), key=lambda kv: kv[1].realized_pnl_sol, reverse=True)
    top_n = ranked[:300]

    # Fetch SOL balances for labeling
    addresses = [addr for addr, _ in top_n]
    sol_balances = rpc.get_balances_lamports(addresses) if addresses else {}

    # Fetch USD prices for conversion (optional)
    sol_usd = be.get_wrapped_sol_price_usd() or 0.0

    now = datetime.utcnow()

    # Prepare outputs
    csv_path = os.path.join(args.out_dir, f"top300_{args.mint}.csv")
    json_path = os.path.join(args.out_dir, f"top300_{args.mint}.json")

    rows: List[dict] = []
    for rank, (addr, st) in enumerate(top_n, start=1):
        sol_balance_lamports = sol_balances.get(addr, 0)
        sol_balance = sol_balance_lamports / 1e9
        labels = {
            "is_new_address": bool(st.first_trade_ts and (now - datetime.fromtimestamp(st.first_trade_ts, tz=timezone.utc).replace(tzinfo=None) <= timedelta(days=args.new_days))),
            "is_daily_active": is_daily_active(st, args.active_days),
            "has_high_sol_balance": sol_balance >= args.high_sol,
        }
        rec = {
            "rank": rank,
            "address": addr,
            "realized_pnl_sol": round(st.realized_pnl_sol, 6),
            "realized_pnl_usd": round(st.realized_pnl_sol * sol_usd, 2) if sol_usd else None,
            "trades_count": st.trades_count,
            "first_trade": format_ts(st.first_trade_ts) if st.first_trade_ts else None,
            "last_trade": format_ts(st.last_trade_ts) if st.last_trade_ts else None,
            "token_bought": round(st.total_bought_tokens, 6),
            "token_sold": round(st.total_sold_tokens, 6),
            "token_hold": round(st.token_amount, 6),
            "sol_balance": round(sol_balance, 6),
            **labels,
        }
        rows.append(rec)

    # Write CSV
    if rows:
        with open(csv_path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print("Wrote:", csv_path)

        with open(json_path, "w") as f:
            json.dump(rows, f, indent=2)
        print("Wrote:", json_path)
    else:
        print("No results computed.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())