#!/usr/bin/env python3
"""
Run analysis for the specific token: fmGLjVuQfBLbWPo5zxc8sSss3ixMW3u3bRP95uGpump
"""

import sys
import os
sys.path.append(os.path.dirname(__file__))

from analyzer import SolanaTokenAnalyzer
import pandas as pd

def main():
    # Token address provided by user
    token_mint = "fmGLjVuQfBLbWPo5zxc8sSss3ixMW3u3bRP95uGpump"
    
    print("=== Solana Token Holder Analysis ===")
    print(f"分析代币: {token_mint}")
    print("目标: 找出最赚钱的300个地址并分类")
    print("-" * 50)
    
    # Initialize analyzer
    analyzer = SolanaTokenAnalyzer()
    
    try:
        # Run analysis
        results_df = analyzer.analyze_token(token_mint, top_n=300)
        
        if not results_df.empty:
            # Save detailed results
            output_file = f"token_analysis_{token_mint[:8]}.csv"
            results_df.to_csv(output_file, index=False, encoding='utf-8-sig')
            
            print(f"\n✅ 分析完成! 详细结果已保存到: {output_file}")
            
            # Generate summary report
            generate_summary_report(results_df, token_mint)
            
        else:
            print("❌ 未能获取到有效数据，可能原因:")
            print("1. 代币地址无效或不存在")
            print("2. 网络连接问题")
            print("3. RPC限制")
            
    except Exception as e:
        print(f"❌ 分析过程中出现错误: {e}")
        print("\n建议:")
        print("1. 检查网络连接")
        print("2. 确认代币地址正确")
        print("3. 稍后重试")

def generate_summary_report(df: pd.DataFrame, token_mint: str):
    """Generate a comprehensive summary report"""
    
    print("\n" + "="*60)
    print("📊 分析报告摘要")
    print("="*60)
    
    # Basic statistics
    print(f"\n📈 基础统计:")
    print(f"   总分析地址数: {len(df)}")
    print(f"   代币合约: {token_mint}")
    
    # Category analysis
    print(f"\n🏷️  地址分类统计:")
    category_stats = {}
    new_addresses = []
    daily_active = []
    high_balance = []
    
    for idx, row in df.iterrows():
        categories = row["分类"].split(", ")
        address = row["地址"]
        
        for category in categories:
            category_stats[category] = category_stats.get(category, 0) + 1
            
            if category == "新地址":
                new_addresses.append({
                    "地址": address,
                    "利润": row["估计利润(SOL)"],
                    "SOL余额": row["SOL余额"]
                })
            elif category == "每日活跃":
                daily_active.append({
                    "地址": address,
                    "利润": row["估计利润(SOL)"],
                    "交易次数": row["交易次数"]
                })
            elif category == "大量SOL余额":
                high_balance.append({
                    "地址": address,
                    "利润": row["估计利润(SOL)"],
                    "SOL余额": row["SOL余额"]
                })
    
    for category, count in category_stats.items():
        percentage = (count / len(df)) * 100
        print(f"   {category}: {count} 个地址 ({percentage:.1f}%)")
    
    # Top performers
    print(f"\n🏆 最赚钱的前10个地址:")
    top_10 = df.head(10)
    for i, (idx, row) in enumerate(top_10.iterrows(), 1):
        print(f"   {i:2d}. {row['地址'][:12]}... ")
        print(f"       利润: {row['估计利润(SOL)']:>8.4f} SOL")
        print(f"       分类: {row['分类']}")
        print(f"       SOL余额: {row['SOL余额']:>6.2f}")
    
    # New addresses analysis
    if new_addresses:
        print(f"\n🆕 新地址详情 (最近30天创建):")
        new_addresses.sort(key=lambda x: x["利润"], reverse=True)
        for i, addr in enumerate(new_addresses[:5], 1):
            print(f"   {i}. {addr['地址'][:12]}... - 利润: {addr['利润']:.4f} SOL - 余额: {addr['SOL余额']:.2f} SOL")
    
    # Daily active addresses
    if daily_active:
        print(f"\n📈 每日活跃地址详情 (高频交易):")
        daily_active.sort(key=lambda x: x["利润"], reverse=True)
        for i, addr in enumerate(daily_active[:5], 1):
            print(f"   {i}. {addr['地址'][:12]}... - 利润: {addr['利润']:.4f} SOL - 交易: {addr['交易次数']} 次")
    
    # High balance addresses
    if high_balance:
        print(f"\n💰 大量SOL余额地址详情:")
        high_balance.sort(key=lambda x: x["SOL余额"], reverse=True)
        for i, addr in enumerate(high_balance[:5], 1):
            print(f"   {i}. {addr['地址'][:12]}... - SOL余额: {addr['SOL余额']:.2f} - 利润: {addr['利润']:.4f} SOL")
    
    # Profitability distribution
    print(f"\n📊 盈利分布:")
    profitable = df[df["估计利润(SOL)"] > 0]
    break_even = df[df["估计利润(SOL)"] == 0]
    losing = df[df["估计利润(SOL)"] < 0]
    
    print(f"   盈利地址: {len(profitable)} 个 ({len(profitable)/len(df)*100:.1f}%)")
    print(f"   盈亏平衡: {len(break_even)} 个 ({len(break_even)/len(df)*100:.1f}%)")
    print(f"   亏损地址: {len(losing)} 个 ({len(losing)/len(df)*100:.1f}%)")
    
    if len(profitable) > 0:
        avg_profit = profitable["估计利润(SOL)"].mean()
        max_profit = profitable["估计利润(SOL)"].max()
        print(f"   平均利润: {avg_profit:.4f} SOL")
        print(f"   最高利润: {max_profit:.4f} SOL")
    
    print("\n" + "="*60)
    print("✅ 分析报告完成")
    print("="*60)

if __name__ == "__main__":
    main()