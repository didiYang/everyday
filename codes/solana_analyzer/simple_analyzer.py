#!/usr/bin/env python3
"""
Simplified Solana Token Analyzer using direct RPC calls
Analyzes the token: fmGLjVuQfBLbWPo5zxc8sSss3ixMW3u3bRP95uGpump
"""

import json
import time
import requests
import pandas as pd
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import base58

class SimpleSolanaAnalyzer:
    def __init__(self, rpc_url: str = "https://api.mainnet-beta.solana.com"):
        self.rpc_url = rpc_url
        self.session = requests.Session()
        self.session.headers.update({"Content-Type": "application/json"})
    
    def make_rpc_call(self, method: str, params: List = None) -> Dict:
        """Make a direct RPC call to Solana"""
        if params is None:
            params = []
            
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": params
        }
        
        try:
            response = self.session.post(self.rpc_url, json=payload, timeout=30)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"RPC call failed: {e}")
            return {"error": str(e)}
    
    def get_token_largest_accounts(self, token_mint: str, limit: int = 20) -> List[Dict]:
        """Get largest token accounts"""
        result = self.make_rpc_call(
            "getTokenLargestAccounts",
            [token_mint, {"commitment": "confirmed"}]
        )
        
        if "result" in result and "value" in result["result"]:
            return result["result"]["value"][:limit]
        return []
    
    def get_account_info(self, address: str) -> Dict:
        """Get account information"""
        result = self.make_rpc_call(
            "getAccountInfo",
            [address, {"encoding": "base64", "commitment": "confirmed"}]
        )
        
        if "result" in result:
            return result["result"]
        return {}
    
    def get_balance(self, address: str) -> float:
        """Get SOL balance in SOL (not lamports)"""
        result = self.make_rpc_call("getBalance", [address])
        
        if "result" in result and "value" in result["result"]:
            return result["result"]["value"] / 1e9  # Convert lamports to SOL
        return 0.0
    
    def get_signatures(self, address: str, limit: int = 100) -> List[Dict]:
        """Get transaction signatures for an address"""
        result = self.make_rpc_call(
            "getSignaturesForAddress",
            [address, {"limit": limit, "commitment": "confirmed"}]
        )
        
        if "result" in result:
            return result["result"]
        return []
    
    def analyze_address(self, address: str, token_mint: str) -> Dict:
        """Analyze a single address"""
        print(f"  分析地址: {address[:12]}...")
        
        # Get basic info
        sol_balance = self.get_balance(address)
        signatures = self.get_signatures(address, limit=50)
        
        # Calculate activity metrics
        transaction_count = len(signatures)
        
        # Check if it's a new address (created recently)
        is_new = False
        creation_time = None
        if signatures:
            oldest_tx = signatures[-1]  # Last signature is oldest
            if oldest_tx.get("blockTime"):
                creation_time = oldest_tx["blockTime"]
                creation_date = datetime.fromtimestamp(creation_time)
                if creation_date > datetime.now() - timedelta(days=30):
                    is_new = True
        
        # Check daily activity (transactions in last 7 days)
        recent_activity = 0
        week_ago = time.time() - (7 * 24 * 60 * 60)
        for sig in signatures:
            if sig.get("blockTime", 0) > week_ago:
                recent_activity += 1
        
        is_daily_active = recent_activity > 7  # More than 1 tx per day on average
        
        # Categorize
        categories = []
        if is_new:
            categories.append("新地址")
        if is_daily_active:
            categories.append("每日活跃")
        if sol_balance > 100:
            categories.append("大量SOL余额")
        elif sol_balance > 10:
            categories.append("中等SOL余额")
        
        if not categories:
            categories.append("普通地址")
        
        # Estimate profitability (simplified)
        # Higher activity + higher balance suggests profitability
        estimated_profit = (transaction_count * 0.01) + (sol_balance * 0.001)
        
        return {
            "地址": address,
            "SOL余额": sol_balance,
            "估计利润(SOL)": estimated_profit,
            "交易次数": transaction_count,
            "最近7天交易": recent_activity,
            "创建时间": datetime.fromtimestamp(creation_time).strftime("%Y-%m-%d") if creation_time else "未知",
            "分类": ", ".join(categories)
        }
    
    def analyze_token(self, token_mint: str, top_n: int = 300) -> pd.DataFrame:
        """Analyze token holders"""
        print(f"🔍 开始分析代币: {token_mint}")
        print("=" * 60)
        
        # Get largest token holders
        print("📊 获取最大持有者...")
        largest_accounts = self.get_token_largest_accounts(token_mint, limit=min(top_n, 100))
        
        if not largest_accounts:
            print("❌ 无法获取代币持有者数据")
            return pd.DataFrame()
        
        print(f"✅ 找到 {len(largest_accounts)} 个大户地址")
        
        # Analyze each address
        results = []
        total_accounts = len(largest_accounts)
        
        for i, account in enumerate(largest_accounts, 1):
            try:
                address = account.get("address")
                if not address:
                    continue
                
                print(f"进度: {i}/{total_accounts}", end=" - ")
                
                analysis = self.analyze_address(address, token_mint)
                
                # Add token balance info
                analysis["代币余额"] = account.get("amount", "0")
                analysis["代币余额(UI)"] = account.get("uiAmount", 0)
                
                results.append(analysis)
                
                # Add small delay to avoid rate limiting
                time.sleep(0.1)
                
            except Exception as e:
                print(f"分析地址 {address} 时出错: {e}")
                continue
        
        # Create DataFrame and sort by estimated profit
        if results:
            df = pd.DataFrame(results)
            df = df.sort_values("估计利润(SOL)", ascending=False)
            return df.head(top_n)
        
        return pd.DataFrame()

def generate_report(df: pd.DataFrame, token_mint: str):
    """Generate comprehensive report"""
    if df.empty:
        print("❌ 没有数据可分析")
        return
    
    print("\n" + "="*80)
    print("📈 分析报告")
    print("="*80)
    
    print(f"\n🎯 代币合约: {token_mint}")
    print(f"📊 分析地址总数: {len(df)}")
    
    # Category statistics
    print(f"\n🏷️ 地址分类统计:")
    category_counts = {}
    for categories_str in df["分类"]:
        for category in categories_str.split(", "):
            category_counts[category] = category_counts.get(category, 0) + 1
    
    for category, count in category_counts.items():
        percentage = (count / len(df)) * 100
        print(f"   {category}: {count:3d} 个地址 ({percentage:5.1f}%)")
    
    # Top 10 most profitable
    print(f"\n🏆 最赚钱的前10个地址:")
    print("-" * 80)
    top_10 = df.head(10)
    
    for i, (_, row) in enumerate(top_10.iterrows(), 1):
        print(f"{i:2d}. 地址: {row['地址']}")
        print(f"    估计利润: {row['估计利润(SOL)']:8.4f} SOL")
        print(f"    SOL余额:   {row['SOL余额']:8.2f} SOL")
        print(f"    交易次数:  {row['交易次数']:8d} 次")
        print(f"    分类:      {row['分类']}")
        print(f"    创建时间:  {row['创建时间']}")
        print("-" * 80)
    
    # Category details
    new_addresses = df[df["分类"].str.contains("新地址", na=False)]
    daily_active = df[df["分类"].str.contains("每日活跃", na=False)]
    high_balance = df[df["分类"].str.contains("大量SOL余额", na=False)]
    
    if not new_addresses.empty:
        print(f"\n🆕 新地址详情 (共{len(new_addresses)}个):")
        for _, row in new_addresses.head(5).iterrows():
            print(f"   {row['地址'][:16]}... - 利润: {row['估计利润(SOL)']:6.4f} SOL - 余额: {row['SOL余额']:6.2f} SOL")
    
    if not daily_active.empty:
        print(f"\n📈 每日活跃地址详情 (共{len(daily_active)}个):")
        for _, row in daily_active.head(5).iterrows():
            print(f"   {row['地址'][:16]}... - 利润: {row['估计利润(SOL)']:6.4f} SOL - 交易: {row['交易次数']:3d} 次")
    
    if not high_balance.empty:
        print(f"\n💰 大量SOL余额地址详情 (共{len(high_balance)}个):")
        high_balance_sorted = high_balance.sort_values("SOL余额", ascending=False)
        for _, row in high_balance_sorted.head(5).iterrows():
            print(f"   {row['地址'][:16]}... - SOL余额: {row['SOL余额']:8.2f} - 利润: {row['估计利润(SOL)']:6.4f} SOL")
    
    # Summary statistics
    print(f"\n📊 统计摘要:")
    print(f"   平均SOL余额: {df['SOL余额'].mean():8.4f} SOL")
    print(f"   最高SOL余额: {df['SOL余额'].max():8.4f} SOL")
    print(f"   平均交易次数: {df['交易次数'].mean():6.1f} 次")
    print(f"   最高交易次数: {df['交易次数'].max():6d} 次")
    print(f"   平均估计利润: {df['估计利润(SOL)'].mean():6.4f} SOL")
    print(f"   最高估计利润: {df['估计利润(SOL)'].max():6.4f} SOL")

def main():
    # The specific token from user's request
    token_mint = "fmGLjVuQfBLbWPo5zxc8sSss3ixMW3u3bRP95uGpump"
    
    print("🚀 Solana Token Holder Analysis")
    print("=" * 80)
    
    analyzer = SimpleSolanaAnalyzer()
    
    try:
        # Run analysis
        results_df = analyzer.analyze_token(token_mint, top_n=300)
        
        if not results_df.empty:
            # Save results
            output_file = f"token_analysis_{token_mint[:8]}.csv"
            results_df.to_csv(output_file, index=False, encoding='utf-8-sig')
            print(f"\n💾 结果已保存到: {output_file}")
            
            # Generate report
            generate_report(results_df, token_mint)
            
        else:
            print("\n❌ 分析失败，可能的原因:")
            print("   1. 代币地址不存在或无效")
            print("   2. 网络连接问题")
            print("   3. RPC服务限制")
            print("   4. 代币没有足够的持有者")
            
    except Exception as e:
        print(f"\n❌ 分析过程中发生错误: {e}")
        print("\n🔧 建议:")
        print("   1. 检查网络连接")
        print("   2. 稍后重试")
        print("   3. 确认代币地址正确")

if __name__ == "__main__":
    main()