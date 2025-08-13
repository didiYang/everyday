#!/usr/bin/env python3
import os
import sys
import time
import json
import math
import argparse
import datetime as dt
from typing import Dict, Any, List, Optional, Tuple
from collections import defaultdict, Counter

import requests
from dateutil import tz
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

UTC = tz.gettz('UTC')

BIRDEYE_PUBLIC_BASES = [
    "https://public-api.birdeye.so",
    "https://client-api.birdeye.so",
]

DEXSCREENER_BASE = "https://api.dexscreener.com"

DEFAULT_RPC = os.environ.get("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
BIRDEYE_API_KEY = os.environ.get("BIRDEYE_API_KEY", "")

HEADERS_BIRDEYE = {
    "accept": "application/json",
    "content-type": "application/json",
}
if BIRDEYE_API_KEY:
    HEADERS_BIRDEYE["X-API-KEY"] = BIRDEYE_API_KEY


class RecoverableHTTPError(Exception):
    pass


@retry(stop=stop_after_attempt(4), wait=wait_exponential(multiplier=0.8, min=0.5, max=8),
       retry=retry_if_exception_type(RecoverableHTTPError))
def http_get_json(url: str, headers: Optional[Dict[str, str]] = None, params: Optional[Dict[str, Any]] = None) -> Any:
    try:
        resp = requests.get(url, headers=headers, params=params, timeout=30)
    except requests.RequestException as e:
        raise RecoverableHTTPError(str(e))
    if resp.status_code >= 500:
        raise RecoverableHTTPError(f"{resp.status_code} server error")
    if resp.status_code == 429:
        raise RecoverableHTTPError("429 Too Many Requests")
    if resp.status_code != 200:
        # Return empty result but don't crash
        raise RecoverableHTTPError(f"HTTP {resp.status_code}: {resp.text[:200]}")
    try:
        return resp.json()
    except Exception:
        # Try to parse as text
        text = resp.text
        if text.strip().startswith('{') or text.strip().startswith('['):
            return json.loads(text)
        raise RecoverableHTTPError("Non-JSON response")


def now_ts() -> int:
    return int(time.time())


def iso_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts, UTC).isoformat()


def fetch_birdeye_trades(mint: str, limit: int = 1000, max_pages: int = 20) -> List[Dict[str, Any]]:
    trades: List[Dict[str, Any]] = []
    if not BIRDEYE_API_KEY:
        # Public may be blocked; still attempt but warn
        print("[warn] BIRDEYE_API_KEY is not set; trade fetch may fail due to rate limits or block.", file=sys.stderr)
    for base in BIRDEYE_PUBLIC_BASES:
        # Try v3 defi trades endpoint variants
        for path in [
            f"{base}/defi/v3/solana/trades",
            f"{base}/public/solana/token_trades",
            f"{base}/defi/txs/token",
        ]:
            offset = 0
            pages = 0
            while pages < max_pages:
                params = {"address": mint, "offset": offset, "limit": limit}
                try:
                    data = http_get_json(path, headers=HEADERS_BIRDEYE, params=params)
                except RecoverableHTTPError as e:
                    # break to try next path/base
                    break
                # Normalize: birdeye returns {data: {items: [...]}} or {data: [...]}
                items = None
                if isinstance(data, dict):
                    inner = data.get("data") if isinstance(data.get("data"), (dict, list)) else data
                    if isinstance(inner, dict):
                        items = inner.get("items") or inner.get("trades") or inner.get("records")
                    elif isinstance(inner, list):
                        items = inner
                if not items:
                    break
                trades.extend(items)
                if len(items) < limit:
                    break
                offset += limit
                pages += 1
            if trades:
                return trades
    return trades


def fetch_dexscreener_pairs(mint: str) -> List[Dict[str, Any]]:
    url = f"{DEXSCREENER_BASE}/latest/dex/tokens/{mint}"
    try:
        data = http_get_json(url)
    except RecoverableHTTPError:
        return []
    if isinstance(data, dict) and isinstance(data.get("pairs"), list):
        return data["pairs"]
    return []


def fetch_dexscreener_trades_for_pair(pair_address: str) -> List[Dict[str, Any]]:
    # Endpoint format varies; try two possibilities
    candidates = [
        f"{DEXSCREENER_BASE}/latest/dex/trades/solana/{pair_address}",
        f"{DEXSCREENER_BASE}/latest/dex/trades?pairAddress={pair_address}",
    ]
    for url in candidates:
        try:
            data = http_get_json(url)
        except RecoverableHTTPError:
            continue
        if isinstance(data, dict):
            items = data.get("trades") or data.get("pairs") or data.get("records")
            if isinstance(items, list) and items:
                return items
    return []


def unify_trade_record(raw: Dict[str, Any], mint: str) -> Optional[Dict[str, Any]]:
    # Attempt to normalize Birdeye/Dexscreener trade into a common schema
    # Expected output keys: ts, side (buy/sell), trader, baseAmount, quoteAmount, baseMint, quoteSymbol
    ts = None
    side = None
    trader = None
    base_amount = None
    quote_amount = None
    base_mint = mint
    quote_symbol = None

    # Birdeye examples fields: ts, side, source, maker, taker, price, amount, value, from, to, txHash
    for k in ("ts", "timestamp", "blockTime", "time" ):
        if k in raw:
            try:
                ts = int(raw[k])
                break
            except Exception:
                pass
    if not ts and "block_time" in raw:
        try:
            ts = int(raw["block_time"]) 
        except Exception:
            pass

    for k in ("side", "is_buy"):  # is_buy may be bool
        if k in raw:
            s = raw[k]
            if isinstance(s, str):
                side = s.lower()
            elif isinstance(s, bool):
                side = "buy" if s else "sell"
            break

    trader = raw.get("maker") or raw.get("taker") or raw.get("from") or raw.get("owner") or raw.get("wallet")

    # Amounts: quoteAmount often SOL; baseAmount is token units
    for k in ("quoteAmount", "quote_amount", "quote_amount_in", "quote_volume"):
        if k in raw:
            try:
                quote_amount = float(raw[k])
                break
            except Exception:
                pass
    for k in ("baseAmount", "base_amount", "amount", "token_amount", "base_volume"):
        if k in raw:
            try:
                base_amount = float(raw[k])
                break
            except Exception:
                pass

    quote_symbol = raw.get("quoteSymbol") or raw.get("quote_symbol") or raw.get("quoteMintSymbol")

    # Require minimal fields
    if ts is None or side not in ("buy", "sell") or trader is None or quote_amount is None:
        return None

    return {
        "ts": ts,
        "side": side,
        "trader": trader,
        "baseAmount": base_amount,
        "quoteAmount": quote_amount,
        "baseMint": base_mint,
        "quoteSymbol": quote_symbol or "SOL",  # assume SOL quote when unknown
    }


def fetch_all_trades(mint: str) -> List[Dict[str, Any]]:
    trades_raw = fetch_birdeye_trades(mint)
    trades: List[Dict[str, Any]] = []
    for tr in trades_raw:
        uni = unify_trade_record(tr, mint)
        if uni:
            trades.append(uni)
    # If empty, try Dexscreener pairs/trades as fallback
    if not trades:
        pairs = fetch_dexscreener_pairs(mint)
        seen = set()
        for p in pairs:
            pair_addr = p.get("pairAddress") or p.get("pair_address") or p.get("pairAddressSolana")
            if not pair_addr or pair_addr in seen:
                continue
            seen.add(pair_addr)
            raw_list = fetch_dexscreener_trades_for_pair(pair_addr)
            for tr in raw_list:
                uni = unify_trade_record(tr, mint)
                if uni:
                    trades.append(uni)
    # Sort by time asc
    trades.sort(key=lambda x: x["ts"])
    return trades


def compute_wallet_pnl(trades: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    per: Dict[str, Dict[str, Any]] = {}
    for tr in trades:
        wallet = tr["trader"]
        if wallet not in per:
            per[wallet] = {
                "sol_spent": 0.0,
                "sol_received": 0.0,
                "num_buys": 0,
                "num_sells": 0,
                "first_trade_ts": tr["ts"],
                "last_trade_ts": tr["ts"],
                "days_set": set(),
            }
        d = per[wallet]
        day = dt.datetime.fromtimestamp(tr["ts"], UTC).date()
        d["days_set"].add(day)
        d["first_trade_ts"] = min(d["first_trade_ts"], tr["ts"])
        d["last_trade_ts"] = max(d["last_trade_ts"], tr["ts"])
        if tr["side"] == "buy":
            d["num_buys"] += 1
            d["sol_spent"] += float(tr["quoteAmount"] or 0.0)
        elif tr["side"] == "sell":
            d["num_sells"] += 1
            d["sol_received"] += float(tr["quoteAmount"] or 0.0)
    # Finalize
    for w, d in per.items():
        d["realized_pnl_sol"] = d["sol_received"] - d["sol_spent"]
    return per


def label_new_and_active(per: Dict[str, Dict[str, Any]], new_days: int, active_days: int) -> None:
    now = dt.datetime.now(UTC).date()
    window_days = [now - dt.timedelta(days=i) for i in range(active_days)][::-1]
    for w, d in per.items():
        first_date = dt.datetime.fromtimestamp(d["first_trade_ts"], UTC).date()
        d["is_new"] = (now - first_date).days <= new_days
        d["is_daily_active"] = all(day in d["days_set"] for day in window_days)


def batch_get_balance(addresses: List[str], rpc_url: str = DEFAULT_RPC, batch_size: int = 100) -> Dict[str, float]:
    results: Dict[str, float] = {}
    session = requests.Session()
    headers = {"content-type": "application/json"}
    for i in range(0, len(addresses), batch_size):
        batch = addresses[i:i + batch_size]
        payload = []
        for j, addr in enumerate(batch):
            payload.append({
                "jsonrpc": "2.0",
                "id": j + 1,
                "method": "getBalance",
                "params": [addr, {"commitment": "confirmed"}],
            })
        try:
            resp = session.post(rpc_url, headers=headers, json=payload, timeout=30)
            if resp.status_code != 200:
                continue
            arr = resp.json()
            if not isinstance(arr, list):
                continue
            for item, addr in zip(arr, batch):
                lamports = 0
                try:
                    lamports = int(item.get("result", {}).get("value", 0))
                except Exception:
                    lamports = 0
                results[addr] = lamports / 1_000_000_000
        except requests.RequestException:
            continue
    return results


def save_csv(rows: List[Dict[str, Any]], out_path: str) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    # Define columns
    cols = [
        "rank", "address", "realized_pnl_sol", "num_buys", "num_sells",
        "first_trade_at", "last_trade_at", "is_new", "is_daily_active",
        "sol_balance", "label"
    ]
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(",".join(cols) + "\n")
        for r in rows:
            f.write(",".join([
                str(r.get(c, "")) for c in cols
            ]) + "\n")


def main():
    parser = argparse.ArgumentParser(description="Compute Top 300 profitable addresses for a Solana token mint")
    parser.add_argument('--mint', required=True, help='Token mint address')
    parser.add_argument('--new-days', type=int, default=14, help='Days to consider a trader new (first trade within N days)')
    parser.add_argument('--active-days', type=int, default=7, help='Daily-active window (traded every day over last D days)')
    parser.add_argument('--large-sol-threshold', type=float, default=100.0, help='SOL balance threshold to label large balance')
    parser.add_argument('--out', default='reports/top300.csv', help='Output CSV path')

    args = parser.parse_args()

    mint = args.mint
    print(f"[info] Fetching trades for mint: {mint}")
    trades = fetch_all_trades(mint)
    if not trades:
        print("[error] No trades fetched. Provide API keys or try again later.", file=sys.stderr)
        sys.exit(2)

    print(f"[info] Trades fetched: {len(trades)}")
    per = compute_wallet_pnl(trades)
    print(f"[info] Unique traders: {len(per)}")

    label_new_and_active(per, args.new_days, args.active_days)

    # Rank by realized_pnl_sol desc
    ranked = sorted(per.items(), key=lambda kv: kv[1]["realized_pnl_sol"], reverse=True)
    top = ranked[:300]
    addresses = [addr for addr, _ in top]

    # Fetch balances
    print(f"[info] Querying SOL balances for top {len(addresses)} addresses via RPC: {DEFAULT_RPC}")
    balances = batch_get_balance(addresses)

    rows: List[Dict[str, Any]] = []
    for rank_index, (addr, d) in enumerate(top, start=1):
        sol_balance = balances.get(addr, 0.0)
        label_flags = []
        if d.get("is_new"):
            label_flags.append("NEW")
        if d.get("is_daily_active"):
            label_flags.append("DAILY_ACTIVE")
        if sol_balance >= args.large_sol_threshold:
            label_flags.append("LARGE_SOL_BAL")
        rows.append({
            "rank": rank_index,
            "address": addr,
            "realized_pnl_sol": f"{d['realized_pnl_sol']:.6f}",
            "num_buys": d["num_buys"],
            "num_sells": d["num_sells"],
            "first_trade_at": iso_ts(d["first_trade_ts"]),
            "last_trade_at": iso_ts(d["last_trade_ts"]),
            "is_new": str(d.get("is_new", False)).lower(),
            "is_daily_active": str(d.get("is_daily_active", False)).lower(),
            "sol_balance": f"{sol_balance:.6f}",
            "label": ";".join(label_flags),
        })

    save_csv(rows, args.out)
    print(f"[ok] Saved {len(rows)} rows to {args.out}")


if __name__ == '__main__':
    main()