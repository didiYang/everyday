import json
import os
from typing import Any, Dict, List, Optional

import requests
from tenacity import retry, stop_after_attempt, wait_exponential


DEFAULT_RPC_URL = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")


class SolanaRPC:
    def __init__(self, rpc_url: Optional[str] = None, timeout_seconds: int = 20) -> None:
        self.rpc_url = rpc_url or DEFAULT_RPC_URL
        self.timeout_seconds = timeout_seconds
        self.session = requests.Session()

    @retry(stop=stop_after_attempt(4), wait=wait_exponential(multiplier=1, min=1, max=8))
    def call(self, method: str, params: Any) -> Any:
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        resp = self.session.post(self.rpc_url, json=payload, timeout=self.timeout_seconds)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise RuntimeError(f"RPC error: {data['error']}")
        return data["result"]

    def get_mint_decimals(self, mint: str) -> int:
        res = self.call("getAccountInfo", [mint, {"encoding": "jsonParsed"}])
        info = res.get("value", {}).get("data", {}).get("parsed", {}).get("info", {})
        decimals = info.get("decimals")
        if decimals is None:
            return 0
        return int(decimals)

    def get_balances_lamports(self, addresses: List[str]) -> Dict[str, int]:
        # Use batch JSON-RPC
        batch = []
        for idx, addr in enumerate(addresses):
            batch.append({
                "jsonrpc": "2.0",
                "id": idx + 1,
                "method": "getBalance",
                "params": [addr, {"commitment": "confirmed"}],
            })
        resp = self.session.post(self.rpc_url, data=json.dumps(batch), headers={"Content-Type": "application/json"}, timeout=self.timeout_seconds)
        resp.raise_for_status()
        results = resp.json()
        out: Dict[str, int] = {}
        for i, item in enumerate(results):
            if isinstance(item, dict) and "result" in item:
                out[addresses[i]] = item["result"].get("value", 0)
        return out