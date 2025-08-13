import os
import time
from typing import Dict, List, Optional, Any

import requests
from tenacity import retry, stop_after_attempt, wait_exponential


BIRDEYE_BASE_URL = "https://public-api.birdeye.so"


class BirdeyeAuthError(Exception):
    pass


class BirdeyeRateLimitError(Exception):
    pass


class BirdeyeClient:
    def __init__(self, api_key: Optional[str] = None, timeout_seconds: int = 20) -> None:
        self.api_key = api_key or os.getenv("BIRDEYE_API_KEY")
        self.session = requests.Session()
        self.timeout_seconds = timeout_seconds
        if not self.api_key:
            raise BirdeyeAuthError(
                "BIRDEYE_API_KEY is required. Set env var BIRDEYE_API_KEY or pass api_key explicitly."
            )

    def _headers(self) -> Dict[str, str]:
        return {
            "accept": "application/json",
            "x-chain": "solana",
            "X-API-KEY": self.api_key,
            "User-Agent": "pump-tools/1.0",
        }

    @retry(stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=1, max=10))
    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{BIRDEYE_BASE_URL}{path}"
        resp = self.session.get(url, params=params or {}, headers=self._headers(), timeout=self.timeout_seconds)
        if resp.status_code == 429:
            # Rate limited
            raise BirdeyeRateLimitError("Rate limited by Birdeye API")
        resp.raise_for_status()
        return resp.json()

    def get_token_price_usd(self, mint: str) -> Optional[float]:
        try:
            data = self._get("/defi/price", params={"address": mint})
            # Shape: { "success": true, "data": { "value": {"price": 0.123, ...}} }
            if not data:
                return None
            value = (
                data.get("data", {}).get("value")
                if isinstance(data.get("data"), dict)
                else data.get("data")
            )
            if isinstance(value, dict) and isinstance(value.get("price"), (int, float)):
                return float(value["price"])  # USD
            if isinstance(data.get("data"), dict) and isinstance(data["data"].get("price"), (int, float)):
                return float(data["data"]["price"])  # USD
        except Exception:
            return None
        return None

    def get_wrapped_sol_price_usd(self) -> Optional[float]:
        # wSOL mint
        return self.get_token_price_usd("So11111111111111111111111111111111111111112")

    def iter_token_swaps(self, mint: str, limit_per_page: int = 1000, max_pages: Optional[int] = None):
        """
        Iterate swap transactions for a token mint in reverse-chronological order using Birdeye.
        Endpoint: /defi/txs/token?address=<mint>&type=swap&offset=<offset>&limit=<limit>
        The response structure may vary; we normalize a minimal subset.
        """
        assert 1 <= limit_per_page <= 1000
        offset = 0
        page = 0
        while True:
            if max_pages is not None and page >= max_pages:
                break
            params = {
                "address": mint,
                "type": "swap",
                "offset": offset,
                "limit": limit_per_page,
                # You can also pass from/until if needed
            }
            data = self._get("/defi/txs/token", params=params)
            if not data:
                break
            # Tried shapes observed in docs/samples:
            # {
            #   "success": true,
            #   "data": [ { txHash, blockUnixTime, owner, inToken, outToken, inAmount, outAmount, ... }, ... ]
            # }
            items = []
            if isinstance(data, dict):
                if isinstance(data.get("data"), list):
                    items = data["data"]
                elif isinstance(data.get("data"), dict) and isinstance(data["data"].get("items"), list):
                    items = data["data"]["items"]
                elif isinstance(data.get("items"), list):
                    items = data["items"]
            if not items:
                break
            for raw in items:
                # Normalize
                yield self._normalize_swap(raw)
            # Pagination
            got = len(items)
            if got < limit_per_page:
                break
            offset += got
            page += 1
            # brief pause to be gentle
            time.sleep(0.2)

    @staticmethod
    def _normalize_swap(raw: Dict[str, Any]) -> Dict[str, Any]:
        """
        Normalize a Birdeye swap to a common schema.
        Returns keys: tx_hash, ts, owner, in_mint, out_mint, in_amount, out_amount
        Amounts are raw token amounts (not adjusted for decimals), as Birdeye often returns decimal amounts already.
        """
        # Attempt different field names
        tx_hash = raw.get("txHash") or raw.get("tx_hash") or raw.get("signature")
        ts = raw.get("blockUnixTime") or raw.get("timestamp") or raw.get("time")
        owner = raw.get("owner") or raw.get("user") or raw.get("trader") or raw.get("wallet")

        # When Birdeye returns tokens detail
        in_token = raw.get("inToken") or raw.get("tokenIn") or raw.get("fromToken")
        out_token = raw.get("outToken") or raw.get("tokenOut") or raw.get("toToken")

        in_mint = None
        out_mint = None
        if isinstance(in_token, dict):
            in_mint = in_token.get("address") or in_token.get("mint")
        if isinstance(out_token, dict):
            out_mint = out_token.get("address") or out_token.get("mint")

        # Amounts may be under multiple fields and possibly strings
        in_amount = raw.get("inAmount") or raw.get("amountIn") or raw.get("in_amount") or raw.get("fromAmount")
        out_amount = raw.get("outAmount") or raw.get("amountOut") or raw.get("out_amount") or raw.get("toAmount")

        def to_float(x: Any) -> Optional[float]:
            try:
                if x is None:
                    return None
                return float(x)
            except Exception:
                return None

        return {
            "tx_hash": tx_hash,
            "ts": int(ts) if ts is not None else None,
            "owner": owner,
            "in_mint": in_mint,
            "out_mint": out_mint,
            "in_amount": to_float(in_amount),
            "out_amount": to_float(out_amount),
            "raw": raw,
        }