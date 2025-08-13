# Solana Token Holder Analyzer

This tool analyzes token holders for a specific Solana token and identifies the most profitable addresses, categorizing them by activity patterns and SOL balance.

## Features

- Fetch token holder data from Solana blockchain
- Calculate profitability for each address
- Categorize addresses as:
  - New addresses (recently created)
  - Daily active addresses (consistent activity)
  - High SOL balance addresses
- Generate comprehensive reports

## Usage

```bash
python analyzer.py --token fmGLjVuQfBLbWPo5zxc8sSss3ixMW3u3bRP95uGpump --top 300
```

## Requirements

- Python 3.8+
- solana-py
- requests
- pandas
- datetime

## Installation

```bash
pip install -r requirements.txt
```