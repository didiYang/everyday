#!/usr/bin/env python3
"""
Solana Token Holder Analyzer
Analyzes token holders and identifies most profitable addresses
"""

import asyncio
import argparse
import json
import time
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
import requests
import pandas as pd
import base58
from solders.pubkey import Pubkey
from solders.rpc.requests import GetAccountInfo, GetBalance, GetTokenAccountsByOwner, GetSignaturesForAddress, GetTransaction
from solders.rpc.responses import GetAccountInfoResp, GetBalanceResp
import aiohttp

class SolanaTokenAnalyzer:
    def __init__(self, rpc_url: str = "https://api.mainnet-beta.solana.com"):
        self.rpc_url = rpc_url
        self.session = requests.Session()
        
    def get_token_accounts(self, token_mint: str, limit: int = 1000) -> List[Dict]:
        """Fetch token accounts for a specific mint"""
        try:
            mint_pubkey = PublicKey(token_mint)
            response = self.client.get_token_accounts_by_owner(
                PublicKey("11111111111111111111111111111112"),  # System Program
                {"mint": mint_pubkey},
                {"encoding": "jsonParsed"}
            )
            
            if response.value:
                return response.value[:limit]
            return []
        except Exception as e:
            print(f"Error fetching token accounts: {e}")
            return []
    
    def get_account_info(self, address: str) -> Dict:
        """Get account information including SOL balance and creation time"""
        try:
            pubkey = PublicKey(address)
            account_info = self.client.get_account_info(pubkey)
            balance = self.client.get_balance(pubkey)
            
            # Get account creation time by fetching first transaction
            signatures = self.client.get_signatures_for_address(
                pubkey, 
                limit=1000
            )
            
            creation_time = None
            if signatures.value:
                # Get the oldest signature
                oldest_sig = signatures.value[-1]
                creation_time = oldest_sig.block_time
            
            return {
                "address": address,
                "sol_balance": balance.value / 1e9,  # Convert lamports to SOL
                "creation_time": creation_time,
                "account_exists": account_info.value is not None
            }
        except Exception as e:
            print(f"Error getting account info for {address}: {e}")
            return {
                "address": address,
                "sol_balance": 0,
                "creation_time": None,
                "account_exists": False
            }
    
    def get_transaction_history(self, address: str, days: int = 30) -> List[Dict]:
        """Get transaction history for profitability analysis"""
        try:
            pubkey = PublicKey(address)
            signatures = self.client.get_signatures_for_address(
                pubkey,
                limit=1000
            )
            
            transactions = []
            cutoff_time = time.time() - (days * 24 * 60 * 60)
            
            for sig_info in signatures.value:
                if sig_info.block_time and sig_info.block_time > cutoff_time:
                    tx = self.client.get_transaction(
                        sig_info.signature,
                        {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}
                    )
                    if tx.value:
                        transactions.append({
                            "signature": sig_info.signature,
                            "block_time": sig_info.block_time,
                            "transaction": tx.value
                        })
            
            return transactions
        except Exception as e:
            print(f"Error getting transaction history for {address}: {e}")
            return []
    
    def calculate_profitability(self, address: str, token_mint: str) -> Dict:
        """Calculate profitability for an address"""
        transactions = self.get_transaction_history(address, days=30)
        
        total_bought = 0
        total_sold = 0
        total_spent_sol = 0
        total_received_sol = 0
        
        for tx_data in transactions:
            tx = tx_data["transaction"]
            if not tx.get("transaction", {}).get("message"):
                continue
                
            # Analyze pre and post token balances
            pre_balances = tx.get("meta", {}).get("preTokenBalances", [])
            post_balances = tx.get("meta", {}).get("postTokenBalances", [])
            
            # Calculate token changes
            for pre_bal in pre_balances:
                if pre_bal.get("mint") == token_mint and pre_bal.get("owner") == address:
                    for post_bal in post_balances:
                        if (post_bal.get("mint") == token_mint and 
                            post_bal.get("owner") == address and
                            post_bal.get("accountIndex") == pre_bal.get("accountIndex")):
                            
                            pre_amount = float(pre_bal.get("uiTokenAmount", {}).get("uiAmount", 0))
                            post_amount = float(post_bal.get("uiTokenAmount", {}).get("uiAmount", 0))
                            
                            token_change = post_amount - pre_amount
                            if token_change > 0:
                                total_bought += token_change
                            else:
                                total_sold += abs(token_change)
        
        # Calculate net profit (simplified)
        net_tokens = total_bought - total_sold
        estimated_profit = net_tokens * 0.001  # Placeholder calculation
        
        return {
            "total_bought": total_bought,
            "total_sold": total_sold,
            "net_tokens": net_tokens,
            "estimated_profit_sol": estimated_profit,
            "transaction_count": len(transactions)
        }
    
    def categorize_address(self, account_info: Dict, profitability: Dict) -> List[str]:
        """Categorize address based on various criteria"""
        categories = []
        
        # Check if new address (created in last 30 days)
        if account_info["creation_time"]:
            creation_date = datetime.fromtimestamp(account_info["creation_time"])
            if creation_date > datetime.now() - timedelta(days=30):
                categories.append("新地址")
        
        # Check if daily active (high transaction count)
        if profitability["transaction_count"] > 20:  # More than 20 transactions in 30 days
            categories.append("每日活跃")
        
        # Check if high SOL balance
        if account_info["sol_balance"] > 100:  # More than 100 SOL
            categories.append("大量SOL余额")
        elif account_info["sol_balance"] > 10:
            categories.append("中等SOL余额")
        
        return categories if categories else ["普通地址"]
    
    def analyze_token(self, token_mint: str, top_n: int = 300) -> pd.DataFrame:
        """Main analysis function"""
        print(f"开始分析代币: {token_mint}")
        print("获取代币持有者...")
        
        # Get token accounts
        token_accounts = self.get_token_accounts(token_mint, limit=1000)
        print(f"找到 {len(token_accounts)} 个代币账户")
        
        results = []
        
        for i, account in enumerate(token_accounts[:500]):  # Limit to 500 for performance
            try:
                address = account["account"]["data"]["parsed"]["info"]["owner"]
                print(f"分析地址 {i+1}/500: {address[:8]}...")
                
                # Get account info
                account_info = self.get_account_info(address)
                
                # Calculate profitability
                profitability = self.calculate_profitability(address, token_mint)
                
                # Categorize address
                categories = self.categorize_address(account_info, profitability)
                
                result = {
                    "地址": address,
                    "SOL余额": account_info["sol_balance"],
                    "估计利润(SOL)": profitability["estimated_profit_sol"],
                    "买入代币数量": profitability["total_bought"],
                    "卖出代币数量": profitability["total_sold"],
                    "净持有量": profitability["net_tokens"],
                    "交易次数": profitability["transaction_count"],
                    "创建时间": datetime.fromtimestamp(account_info["creation_time"]).strftime("%Y-%m-%d") if account_info["creation_time"] else "未知",
                    "分类": ", ".join(categories)
                }
                
                results.append(result)
                
            except Exception as e:
                print(f"分析地址时出错: {e}")
                continue
        
        # Convert to DataFrame and sort by profitability
        df = pd.DataFrame(results)
        if not df.empty:
            df = df.sort_values("估计利润(SOL)", ascending=False).head(top_n)
        
        return df

def main():
    parser = argparse.ArgumentParser(description="Solana Token Holder Analyzer")
    parser.add_argument("--token", required=True, help="Token mint address")
    parser.add_argument("--top", type=int, default=300, help="Number of top addresses to analyze")
    parser.add_argument("--output", default="analysis_results.csv", help="Output file name")
    
    args = parser.parse_args()
    
    analyzer = SolanaTokenAnalyzer()
    
    print("开始分析...")
    results_df = analyzer.analyze_token(args.token, args.top)
    
    if not results_df.empty:
        # Save to CSV
        results_df.to_csv(args.output, index=False, encoding='utf-8-sig')
        print(f"\n分析完成! 结果已保存到 {args.output}")
        
        # Display summary
        print("\n=== 分析摘要 ===")
        print(f"总分析地址数: {len(results_df)}")
        
        # Category breakdown
        print("\n=== 地址分类统计 ===")
        category_counts = {}
        for categories in results_df["分类"]:
            for category in categories.split(", "):
                category_counts[category] = category_counts.get(category, 0) + 1
        
        for category, count in category_counts.items():
            print(f"{category}: {count} 个地址")
        
        # Top 10 most profitable
        print("\n=== 前10最赚钱地址 ===")
        top_10 = results_df.head(10)
        for idx, row in top_10.iterrows():
            print(f"{row['地址'][:8]}... - 利润: {row['估计利润(SOL)']:.4f} SOL - 分类: {row['分类']}")
    
    else:
        print("未找到有效数据")

if __name__ == "__main__":
    main()