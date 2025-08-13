# Solana Token Analyzer - Solana代币分析器

## 概述

这是一个专门用于分析Solana区块链上代币持有者的工具，能够找出最赚钱的300个地址并进行详细分类。

## 功能特性

- 🔍 **代币持有者分析**: 获取指定代币的所有持有者地址
- 💰 **盈利能力计算**: 基于交易历史计算每个地址的盈利/亏损情况
- 📊 **智能分类**: 自动识别新地址、日常活跃地址、大SOL余额地址
- 📈 **排名展示**: 按盈利能力排序展示前300名地址
- 💾 **数据导出**: 将分析结果保存为CSV文件
- 🎨 **美观界面**: 使用Rich库提供彩色终端输出

## 地址分类标准

### 🆕 新地址 (New Addresses)
- 标准: 7天内首次交易的地址
- 特点: 可能是新入场的投资者或机器人账户

### 🔥 日常活跃地址 (Daily Active Addresses)  
- 标准: 活跃天数超过20天的地址
- 特点: 长期持有或频繁交易的用户

### 💎 大SOL余额地址 (Large SOL Balance Addresses)
- 标准: SOL余额超过100的地址
- 特点: 具有较强资金实力的大户

### 🐋 盈利大户 (Profitable Whales)
- 标准: 盈利超过1000 SOL且拥有大SOL余额的地址
- 特点: 最成功的投资者，通常是市场制造者

## 安装说明

### 1. 克隆项目
```bash
git clone <repository-url>
cd solana_token_analyzer
```

### 2. 安装依赖
```bash
pip install -r requirements.txt
```

### 3. 运行分析
```bash
python solana_analyzer.py
```

## 依赖包说明

- `solana-py`: Solana区块链Python客户端
- `solders`: Solana数据结构和类型
- `pandas`: 数据分析和处理
- `numpy`: 数值计算
- `rich`: 终端美化输出
- `requests`: HTTP请求库
- `aiohttp`: 异步HTTP客户端

## 使用方法

### 基本使用
```python
from solana_analyzer import SolanaTokenAnalyzer

# 创建分析器实例
analyzer = SolanaTokenAnalyzer()

# 分析指定代币
token_address = "fmGLjVuQfBLbWPo5zxc8sSss3ixMW3u3bRP95uGpump"
await analyzer.run_analysis(token_address)
```

### 自定义RPC端点
```python
# 使用自定义RPC端点
analyzer = SolanaTokenAnalyzer(rpc_url="https://your-custom-rpc-endpoint.com")
```

## 输出说明

### 终端输出
1. **概览统计**: 显示各类地址的数量和占比
2. **前50名详情**: 展示最赚钱的前50个地址的详细信息
3. **分类统计**: 按类别显示地址统计和排名

### CSV文件输出
生成的CSV文件包含以下字段：
- 排名
- 地址
- 盈利(SOL)
- 代币余额
- SOL余额
- 首次交易日期
- 最后交易日期
- 活跃天数
- 交易次数
- 各种分类标识

## 技术架构

### 核心组件
- `SolanaTokenAnalyzer`: 主要分析器类
- `AddressInfo`: 地址信息数据类
- 异步处理: 使用asyncio提高API调用效率
- 批量处理: 避免API限制，提高分析速度

### 数据流程
1. 获取代币持有者列表
2. 并发分析每个地址的交易历史
3. 计算盈利能力和活跃度指标
4. 按盈利排序并分类
5. 生成报告和导出数据

## 注意事项

### API限制
- 默认使用Solana公共RPC端点，可能有速率限制
- 建议使用付费RPC服务以获得更好的性能
- 内置了请求间隔和批量处理机制

### 数据准确性
- 盈利计算基于历史交易数据和当前价格
- 模拟数据用于演示，实际使用需要真实API数据
- 建议结合多个数据源进行验证

### 性能考虑
- 大量地址分析可能需要较长时间
- 内存使用量与地址数量成正比
- 支持断点续传和结果缓存

## 扩展功能

### 自定义分析指标
```python
# 可以自定义盈利计算逻辑
def custom_profit_calculation(transactions, current_price):
    # 自定义盈利计算
    pass
```

### 多代币分析
```python
# 支持同时分析多个代币
tokens = ["token1", "token2", "token3"]
for token in tokens:
    await analyzer.run_analysis(token)
```

## 故障排除

### 常见问题
1. **RPC连接失败**: 检查网络连接和RPC端点
2. **内存不足**: 减少批量处理大小或使用更强的机器
3. **API限制**: 使用付费RPC服务或增加请求间隔

### 调试模式
```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

## 许可证

本项目采用MIT许可证，详见LICENSE文件。

## 贡献指南

欢迎提交Issue和Pull Request！

1. Fork项目
2. 创建功能分支
3. 提交更改
4. 发起Pull Request

## 联系方式

如有问题或建议，请通过以下方式联系：
- 提交GitHub Issue
- 发送邮件至项目维护者

---

**免责声明**: 本工具仅用于教育和研究目的。投资有风险，请谨慎决策。