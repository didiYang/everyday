#!/usr/bin/env python3

import os
import sys
import argparse
import asyncio
import time
import math
import csv
from collections import defaultdict, deque
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple

try:
    from dotenv import load_dotenv
except Exception:
    load_dotenv = None

import aiohttp

# ----------------------------
# Utilities
# ----------------------------

def utc_now_ts() -> int:
    return int(time.time())


def to_utc_day(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def parse_bool(value: str) -> bool:
    return str(value).lower() in {"1", "true", "yes", "y"}


# ----------------------------
# Birdeye API client
# ----------------------------

class BirdeyeClient:
    def __init__(self, session: aiohttp.ClientSession, api_key: Optional[str] = None, base_url: str = "https://public-api.birdeye.so"):
        self.session = session
        self.api_key = api_key or os.getenv("BIRDEYE_API_KEY")
        self.base_url = base_url.rstrip("/")

    def _headers(self) -> Dict[str, str]:
        headers = {"accept": "application/json"}
        if self.api_key:
            headers["X-API-KEY"] = self.api_key
        return headers

    async def get_token_price(self, mint: str) -> Optional[float]:
        # Endpoint: /defi/price?address=<mint>
        url = f"{self.base_url}/defi/price"
        params = {"address": mint}
        async with self.session.get(url, headers=self._headers(), params=params, timeout=30) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
            # Expected: { data: { value: <price> } }
            try:
                return float(data.get("data", {}).get("value"))
            except Exception:
                return None

    async def iter_token_trades(self, mint: str, start_ts: int, end_ts: int, limit: int = 1000):
        # Attempt Birdeye history_trades style pagination
        # Endpoint hypothesis: /defi/history_trades?address=<mint>&address_type=token&from=<ts>&to=<ts>&page=<n>&limit=<limit>
        page = 1
        while True:
            params = {
                "address": mint,
                "address_type": "token",
                "from": start_ts,
                "to": end_ts,
                "page": page,
                "limit": limit,
            }
            url = f"{self.base_url}/defi/history_trades"
            async with self.session.get(url, headers=self._headers(), params=params, timeout=60) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    raise RuntimeError(f"Birdeye history_trades failed status={resp.status} page={page}: {text[:200]}")
                js = await resp.json()
                items = (js or {}).get("data") or (js or {}).get("items") or (js or {}).get("data", {}).get("items")
                if not items:
                    break
                # Normalize items into a common schema
                for it in items:
                    normalized = self._normalize_trade_item(it)
                    if normalized is not None:
                        yield normalized
                # Heuristic for pagination: break if returned fewer than limit
                if isinstance(items, list) and len(items) < limit:
                    break
                page += 1

    def _normalize_trade_item(self, it: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        # Try to extract fields robustly. Aim for: { ts, trader, side, amount_token, price_quote, txid }
        ts = it.get("blockTime") or it.get("ts") or it.get("time") or it.get("block_time")
        try:
            ts = int(ts)
        except Exception:
            return None

        # Trader field candidates
        trader = it.get("owner") or it.get("address") or it.get("trader") or it.get("maker") or it.get("taker")
        if isinstance(trader, dict):
            trader = trader.get("address") or trader.get("owner")
        if not trader:
            return None

        side = (it.get("side") or it.get("trade_type") or it.get("type") or "").lower()
        if side not in {"buy", "sell"}:
            # Attempt to infer from amounts: positive base amount is buy
            side = "buy" if float(it.get("baseChangeAmount", 0) or 0) > 0 else "sell"

        # Amount in token units
        amount_token = (
            it.get("amount")
            or it.get("baseAmount")
            or it.get("baseChangeAmount")
            or it.get("token_amount")
            or 0
        )
        try:
            amount_token = float(amount_token)
        except Exception:
            amount_token = 0.0

        # Trade price in quote token (likely SOL or USDC). We will treat it as quote unit per token.
        price_quote = it.get("price") or it.get("priceInQuoteToken") or it.get("priceInSol") or it.get("v") or 0
        try:
            price_quote = float(price_quote)
        except Exception:
            price_quote = 0.0

        txid = it.get("txHash") or it.get("txhash") or it.get("signature") or it.get("txid")

        return {
            "ts": ts,
            "trader": trader,
            "side": side,
            "amount_token": amount_token,
            "price_quote": price_quote,
            "txid": txid,
        }


# ----------------------------
# Solana RPC client
# ----------------------------

class SolanaRpcClient:
    def __init__(self, session: aiohttp.ClientSession, rpc_url: Optional[str] = None):
        self.session = session
        self.rpc_url = (rpc_url or os.getenv("SOLANA_RPC_URL") or "https://api.mainnet-beta.solana.com").strip()

    async def get_balances(self, addresses: List[str], batch_size: int = 100) -> Dict[str, float]:
        # Returns SOL balances in SOL (not lamports)
        result: Dict[str, float] = {addr: 0.0 for addr in addresses}
        for i in range(0, len(addresses), batch_size):
            batch = addresses[i : i + batch_size]
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "getMultipleAccounts",
                "params": [batch, {"encoding": "base64"}],
            }
            async with self.session.post(self.rpc_url, json=payload, timeout=60) as resp:
                if resp.status != 200:
                    continue
                js = await resp.json()
                value = (js or {}).get("result", {}).get("value") or []
                for addr, acc in zip(batch, value):
                    try:
                        lamports = acc.get("lamports", 0)
                        result[addr] = float(lamports) / 1_000_000_000
                    except Exception:
                        result[addr] = 0.0
        return result


# ----------------------------
# PnL computation
# ----------------------------

class AddressPnL:
    def __init__(self):
        self.realized_pnl_quote: float = 0.0
        self.position_amount: float = 0.0
        self.cost_lots: deque[Tuple[float, float]] = deque()  # (amount, unit_cost)
        self.buys_amount: float = 0.0
        self.sells_amount: float = 0.0
        self.first_trade_ts: Optional[int] = None
        self.last_trade_ts: Optional[int] = None
        self.activity_days: set[str] = set()

    def apply_trade(self, ts: int, side: str, amount_token: float, price_quote: float):
        if amount_token <= 0:
            return
        self.first_trade_ts = ts if (self.first_trade_ts is None or ts < self.first_trade_ts) else self.first_trade_ts
        self.last_trade_ts = ts if (self.last_trade_ts is None or ts > self.last_trade_ts) else self.last_trade_ts
        self.activity_days.add(to_utc_day(ts))

        if side == "buy":
            self.buys_amount += amount_token
            self.position_amount += amount_token
            self.cost_lots.append((amount_token, price_quote))
        else:
            self.sells_amount += amount_token
            sell_remaining = amount_token
            # FIFO realization
            while sell_remaining > 1e-12 and self.cost_lots:
                lot_amount, lot_cost = self.cost_lots[0]
                take = min(lot_amount, sell_remaining)
                self.realized_pnl_quote += (price_quote - lot_cost) * take
                lot_amount -= take
                sell_remaining -= take
                self.position_amount -= take
                if lot_amount <= 1e-12:
                    self.cost_lots.popleft()
                else:
                    self.cost_lots[0] = (lot_amount, lot_cost)
            # If selling more than position, treat excess as zero-cost (edge-case)
            if sell_remaining > 1e-12:
                self.realized_pnl_quote += price_quote * sell_remaining
                self.position_amount -= sell_remaining

    def average_cost(self) -> float:
        if self.position_amount <= 1e-12:
            return 0.0
        total_cost = 0.0
        total_amount = 0.0
        for amt, unit_cost in self.cost_lots:
            total_cost += amt * unit_cost
            total_amount += amt
        return (total_cost / total_amount) if total_amount > 0 else 0.0


# ----------------------------
# Main logic
# ----------------------------

async def analyze_token(
    token_mint: str,
    days_lookback: int,
    new_days_threshold: int,
    high_sol_threshold: float,
    top_n: int,
    out_csv: str,
    rpc_url: Optional[str],
    birdeye_key: Optional[str],
):
    start_ts = int((datetime.now(tz=timezone.utc) - timedelta(days=days_lookback)).timestamp())
    end_ts = utc_now_ts()

    if load_dotenv:
        load_dotenv()

    async with aiohttp.ClientSession() as session:
        be = BirdeyeClient(session, api_key=birdeye_key)
        rpc = SolanaRpcClient(session, rpc_url=rpc_url)

        # Fetch trades
        addr_to_pnl: Dict[str, AddressPnL] = defaultdict(AddressPnL)
        try:
            async for tr in be.iter_token_trades(token_mint, start_ts, end_ts):
                trader = tr["trader"]
                side = tr["side"]
                ts = tr["ts"]
                amount_token = tr["amount_token"]
                price_quote = tr["price_quote"]
                addr_to_pnl[trader].apply_trade(ts, side, amount_token, price_quote)
        except RuntimeError as e:
            msg = str(e)
            if "Unauthorized" in msg or "status=401" in msg:
                print("Birdeye API returned Unauthorized. Please set a valid BIRDEYE_API_KEY and retry.")
                return
            raise

        if not addr_to_pnl:
            print("No trades found in the selected period. Try increasing --days or verify the token mint.")
            return

        # Current price for unrealized PnL
        current_price = await be.get_token_price(token_mint)
        if current_price is None:
            current_price = 0.0

        # Prepare per-address metrics
        rows: List[Dict[str, Any]] = []
        cutoff_new_ts = int((datetime.now(tz=timezone.utc) - timedelta(days=new_days_threshold)).timestamp())
        all_addresses = list(addr_to_pnl.keys())

        # Fetch SOL balances for labeling
        balances = await rpc.get_balances(all_addresses)

        for addr, pnl in addr_to_pnl.items():
            avg_cost = pnl.average_cost()
            position_value = pnl.position_amount * current_price
            unrealized_pnl = (current_price - avg_cost) * pnl.position_amount if pnl.position_amount > 0 else 0.0
            total_pnl = pnl.realized_pnl_quote + unrealized_pnl

            is_new = (pnl.first_trade_ts or 0) >= cutoff_new_ts

            # Daily active: has trades every day for the last N days
            required_days = {to_utc_day(int((datetime.now(tz=timezone.utc) - timedelta(days=d)).timestamp())) for d in range(days_lookback)}
            is_daily_active = required_days.issubset(pnl.activity_days)

            sol_bal = balances.get(addr, 0.0)
            is_high_sol = sol_bal >= high_sol_threshold

            rows.append({
                "address": addr,
                "realized_pnl": round(pnl.realized_pnl_quote, 8),
                "unrealized_pnl": round(unrealized_pnl, 8),
                "total_pnl": round(total_pnl, 8),
                "buys_amount": round(pnl.buys_amount, 8),
                "sells_amount": round(pnl.sells_amount, 8),
                "position_amount": round(pnl.position_amount, 8),
                "avg_cost": round(avg_cost, 8),
                "current_price": round(current_price, 8),
                "position_value": round(position_value, 8),
                "first_trade_ts": pnl.first_trade_ts,
                "first_trade_utc": datetime.fromtimestamp(pnl.first_trade_ts or 0, tz=timezone.utc).isoformat() if pnl.first_trade_ts else "",
                "last_trade_ts": pnl.last_trade_ts,
                "last_trade_utc": datetime.fromtimestamp(pnl.last_trade_ts or 0, tz=timezone.utc).isoformat() if pnl.last_trade_ts else "",
                "is_new": is_new,
                "is_daily_active": is_daily_active,
                "sol_balance": round(sol_bal, 6),
                "is_high_sol": is_high_sol,
            })

        # Rank by total_pnl desc
        rows.sort(key=lambda r: r["total_pnl"], reverse=True)
        top_rows = rows[:top_n]

        # Write CSV
        fieldnames = list(top_rows[0].keys()) if top_rows else [
            "address","realized_pnl","unrealized_pnl","total_pnl","buys_amount","sells_amount","position_amount","avg_cost","current_price","position_value","first_trade_ts","first_trade_utc","last_trade_ts","last_trade_utc","is_new","is_daily_active","sol_balance","is_high_sol"
        ]
        os.makedirs(os.path.dirname(out_csv), exist_ok=True)
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in top_rows:
                writer.writerow(r)

        print(f"Wrote {len(top_rows)} rows to {out_csv}")


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Analyze top profitable addresses for a Pump.fun token on Solana.")
    parser.add_argument("mint", help="Token mint address (Pump.fun token)")
    parser.add_argument("--days", type=int, default=7, help="Lookback window in days for trades and daily-active check (default: 7)")
    parser.add_argument("--new-days", type=int, default=2, help="An address is 'new' if its first trade with this token is within this many days (default: 2)")
    parser.add_argument("--high-sol", type=float, default=100.0, help="Threshold in SOL to mark an address as high SOL balance (default: 100)")
    parser.add_argument("--top", type=int, default=300, help="Number of top addresses to output (default: 300)")
    parser.add_argument("--out", default="/workspace/codes/pump_profit_analyzer/output/top_addresses.csv", help="Output CSV path")
    parser.add_argument("--rpc", default=os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"), help="Solana RPC URL")
    parser.add_argument("--birdeye-key", default=os.getenv("BIRDEYE_API_KEY", ""), help="Birdeye API key (can also set BIRDEYE_API_KEY env)")
    return parser.parse_args(argv)


async def amain():
    args = parse_args(sys.argv[1:])
    await analyze_token(
        token_mint=args.mint,
        days_lookback=args.days,
        new_days_threshold=args.new_days,
        high_sol_threshold=args.high_sol,
        top_n=args.top,
        out_csv=args.out,
        rpc_url=args.rpc,
        birdeye_key=args.birdeye_key,
    )


def main():
    try:
        asyncio.run(amain())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()