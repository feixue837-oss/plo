# Polymarket Observer

Read-only Python tools for watching Polymarket markets and checking Ethereum / Polygon JSON-RPC endpoints. Standard library only. No API keys in the repo, and no order placement.

系统设计、数据分层、扫描规则、快照归档和免费额度说明见 [设计.md](设计.md)。

## What `polymarket_scanner.py` scans

`polymarket_scanner.py` pulls live market data and flags anomalies:

- **Gamma API** active markets and events (`https://gamma-api.polymarket.com`)
- **CLOB order books** for wide spreads and USD depth imbalances near the best bid/ask
- **Data API v2** `/v2/trades` for large recent trades by cash notional
- **Binary YES/NO** parity breaks from Gamma `outcomePrices` and CLOB bids/asks
- **negRisk** multi-outcome YES sums that drift away from `1.00`
- Largest 24h price movers among liquid markets

## Quick start

```bash
python3 polymarket_scanner.py
python3 polymarket_scanner.py --json scans/latest.json
python3 polymarket_scanner.py --top 10
python3 polymarket_scanner.py --markets 100 --events 50 --books 36
python3 polymarket_scanner.py --help
```

Useful flags:

| Flag | Default | Meaning |
| --- | --- | --- |
| `--markets` | `100` | Active Gamma markets to pull, ordered by 24h volume |
| `--events` | `50` | Active Gamma events to pull |
| `--books` | `36` | Top markets whose CLOB books are inspected |
| `--min-mover-vol` | `50000` | Minimum 24h volume for the movers list |
| `--trade-limit` | `200` | Recent trades to request from Data API v2 |
| `--trade-min-cash` | `5000` | Minimum trade cash notional |
| `--top` | `6` | Rows printed per section |
| `--json` | off | Write the full snapshot to a JSON file |

JSON output is ignored by git (`*.json`). Create `scans/` or `polymarket_scan/` locally if you want to keep snapshots on disk.

## RPC checks

`rpc_check.py` calls `eth_chainId` and `eth_blockNumber` against Ethereum and Polygon.

```bash
export ETH_RPC_URL="https://your-ethereum-rpc.example"
export POLYGON_RPC_URL="https://your-polygon-rpc.example"
python3 rpc_check.py
python3 rpc_check.py --rpc https://polygon-bor-rpc.publicnode.com
python3 rpc_check.py --help
```

- `ETH_RPC_URL` tests Ethereum (expected chain ID `1`). If it is unset, Ethereum is skipped.
- `POLYGON_RPC_URL` tests Polygon (expected chain ID `137`). If it is unset, the helper uses the public fallback `https://polygon-bor-rpc.publicnode.com`.
- `--rpc` tests a single URL and skips the environment variables.
- Pinax Polygon RPC uses host `polygon.rpc.pinax.network` for chain ID `137`. Put the full Pinax URL, including the API key path, in `POLYGON_RPC_URL`. Keep keys in the environment; do not commit them.

Pinax is useful here as a Polygon JSON-RPC provider: `rpc_check.py` can confirm the endpoint is alive and that it reports chain ID 137, which is the chain Polymarket settles on.

## Companion edge scanner

To run the companion edge scanner, see [kentsmallt/polymarket-edge-scanner-lite](https://github.com/kentsmallt/polymarket-edge-scanner-lite).
