from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from collections import defaultdict
from datetime import datetime, timezone

WSOL_MINT = "So11111111111111111111111111111111111111112"


@dataclass
class WalletStats:
    realized_pnl_sol: float = 0.0
    token_amount: float = 0.0  # in token units (adjusted by decimals upstream)
    cost_basis_sol: float = 0.0  # total SOL spent on current holding
    first_trade_ts: Optional[int] = None
    last_trade_ts: Optional[int] = None
    trades_count: int = 0
    active_days: set = field(default_factory=set)
    total_bought_tokens: float = 0.0
    total_sold_tokens: float = 0.0

    def mark_trade_day(self, ts: int) -> None:
        if ts is None:
            return
        dt = datetime.fromtimestamp(ts, tz=timezone.utc).date()
        self.active_days.add(str(dt))


def process_swaps_for_wallets(
    swaps: List[dict],
    token_mint: str,
    token_decimals: int,
) -> Dict[str, WalletStats]:
    """
    Compute per-wallet realized PnL in SOL for swaps involving token_mint and SOL.
    We treat the pair as (token_mint <-> wSOL). Amounts are assumed to be in natural units;
    caller should normalize to token units using decimals if needed.

    swaps: list of normalized swaps with keys: ts, owner, in_mint, out_mint, in_amount, out_amount
    """
    wallets: Dict[str, WalletStats] = defaultdict(WalletStats)

    # We'll iterate oldest -> newest to maintain FIFO-like average cost
    swaps_sorted = sorted([s for s in swaps if s.get("owner")], key=lambda x: x.get("ts") or 0)

    for s in swaps_sorted:
        owner: str = s.get("owner")
        ts: Optional[int] = s.get("ts")
        in_mint: Optional[str] = s.get("in_mint")
        out_mint: Optional[str] = s.get("out_mint")
        in_amount = s.get("in_amount")
        out_amount = s.get("out_amount")

        if owner is None:
            continue

        # We only support swaps directly between token_mint and wSOL
        if not ((in_mint == token_mint and out_mint == WSOL_MINT) or (in_mint == WSOL_MINT and out_mint == token_mint)):
            continue

        stats = wallets[owner]

        if stats.first_trade_ts is None and ts is not None:
            stats.first_trade_ts = ts
        if ts is not None:
            stats.last_trade_ts = ts
        stats.trades_count += 1
        stats.mark_trade_day(ts)

        # Normalize token amounts to whole tokens
        token_factor = 10 ** token_decimals

        if in_mint == WSOL_MINT and out_mint == token_mint:
            # BUY: spend SOL to acquire token
            sol_spent = float(in_amount or 0.0) / (10 ** 9)  # wSOL has 9 decimals
            tokens_acquired = float(out_amount or 0.0) / token_factor

            # Update average cost basis for current holdings
            total_cost_sol = stats.cost_basis_sol + sol_spent
            total_tokens = stats.token_amount + tokens_acquired
            stats.cost_basis_sol = total_cost_sol
            stats.token_amount = total_tokens
            stats.total_bought_tokens += tokens_acquired

        elif in_mint == token_mint and out_mint == WSOL_MINT:
            # SELL: give token, receive SOL
            tokens_sold = float(in_amount or 0.0) / token_factor
            sol_received = float(out_amount or 0.0) / (10 ** 9)

            if tokens_sold <= 0:
                continue

            held_tokens = stats.token_amount
            if held_tokens <= 0:
                # No holdings: treat as zero-cost for now
                stats.realized_pnl_sol += sol_received
                stats.total_sold_tokens += tokens_sold
                continue

            avg_cost_per_token_sol = 0.0
            if stats.cost_basis_sol > 0 and held_tokens > 0:
                avg_cost_per_token_sol = stats.cost_basis_sol / held_tokens

            cost_out = min(tokens_sold, held_tokens) * avg_cost_per_token_sol
            pnl = sol_received - cost_out

            # Update holdings and cost basis
            new_held_tokens = max(0.0, held_tokens - tokens_sold)
            new_cost_basis_sol = max(0.0, stats.cost_basis_sol - cost_out)

            stats.token_amount = new_held_tokens
            stats.cost_basis_sol = new_cost_basis_sol
            stats.realized_pnl_sol += pnl
            stats.total_sold_tokens += tokens_sold

    return wallets


def is_daily_active(stats: WalletStats, days: int, now_ts: Optional[int] = None) -> bool:
    import datetime as _dt

    if days <= 0:
        return False
    now = _dt.datetime.utcfromtimestamp(now_ts) if now_ts else _dt.datetime.utcnow()
    date_set = set(stats.active_days)
    for i in range(days):
        d = (now - _dt.timedelta(days=i)).date()
        if str(d) not in date_set:
            return False
    return True