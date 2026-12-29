# Polymarket Observer

Read-only Python tools for watching Polymarket markets and checking Ethereum / Polygon JSON-RPC endpoints. Standard library only. No API keys in the repo, and no order placement.

系统设计、数据分层、扫描规则、快照归档和免费额度说明见 [设计.md](设计.md)。

公开仪表盘标题为 **Polymarket 现实世界透视图**。合并到 `main` 并打开 GitHub Pages 后，地址是：

https://feixue837-oss.github.io/plo/

## What `polymarket_scanner.py` scans

`polymarket_scanner.py` pulls live market data and flags anomalies:

- **Gamma API** active markets and events (`https://gamma-api.polymarket.com`)
- **CLOB order books** for wide spreads and USD depth imbalances near the best bid/ask
- **Data API v2** `/v2/trades` for large recent trades by cash notional
- **Binary YES/NO** parity breaks from Gamma `outcomePrices` and CLOB bids/asks
- **negRisk** multi-outcome YES sums that drift away from `1.00`
- Largest 24h price movers among liquid markets

The scheduled GitHub Actions scan uses only these free public APIs. It does not call Pinax and does not need secrets.

## Automatic scan every 4 hours

Workflow [`.github/workflows/scan.yml`](.github/workflows/scan.yml) runs:

- every 4 hours, 17 minutes past the hour (`cron: 17 */4 * * *`)
- when you click **Run workflow**
- once when a change lands on `main`

Each successful run:

1. Executes `polymarket_scanner.py`
2. Compacts the raw dump with `compact_snapshot.py`
3. Commits the compact snapshot under `data/history/`
4. Rebuilds the static site and deploys it to GitHub Pages in the **same** workflow

Pushes made with `GITHUB_TOKEN` do not start another workflow, so deploy happens in the scan job itself. History commits use `[skip ci]` and the scan workflow ignores `data/**` pushes, so commits do not loop.

If Polymarket blocks the runner, or the scan comes back empty, the job fails and does **not** overwrite earlier snapshots.

Pull requests run [`.github/workflows/pr-scan.yml`](.github/workflows/pr-scan.yml): they scan and build, but they do not commit data or deploy Pages.

### One-time GitHub Pages setting

This repo currently has Pages turned off. After the automation is on `main`, open:

**Settings → Pages → Build and deployment → Source: GitHub Actions**

Then run the scan workflow once, or wait for the next 4-hour tick. The site is a project page, so asset and data paths are relative and work under `/plo/`.

## History layout

Raw scanner JSON is about 185–240 KB. Compact history keeps the dashboard fields and drops transaction hashes, duplicate book lists, and pretty-print padding.

```text
data/index.json                 # snapshot list, newest first
data/history/YYYY-MM-DDTHHMM.json
```

Times are America/Los_Angeles. Example: `data/history/2026-12-28T0107.json` is the 2026-12-28 01:07 PST scan.

On the dashboard, use **查看哪一次扫描** to open an earlier snapshot. In GitHub, open the same files under `data/history/`, or browse the commit history of that folder.

Estimated growth at 6 scans/day: about **42 KB** per compact snapshot, roughly **90 MB/year** uncompressed in the working tree. Git stores JSON more tightly; packed growth is closer to **15–25 MB/year**. That is far below keeping every raw 185 KB dump (~400 MB/year).

## Quick start

```bash
python3 polymarket_scanner.py
python3 polymarket_scanner.py --json /tmp/scan.raw.json
python3 compact_snapshot.py --in /tmp/scan.raw.json --validate
python3 build_site.py --out dist
python3 -m http.server --directory dist 8080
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

Local raw dumps can go in `scans/` or `snapshots/`. Those directories stay gitignored. The committed archive is the compact `data/history/` folder.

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
- Pinax Polygon RPC uses host `polygon.rpc.pinax.network` for chain ID 137. Put the full Pinax URL, including the API key path, in `POLYGON_RPC_URL`. Keep keys in the environment; do not commit them.

The 4-hour GitHub scan does not use Pinax. `rpc_check.py` remains a separate manual helper.

## Companion edge scanner

To run the companion edge scanner, see [kentsmallt/polymarket-edge-scanner-lite](https://github.com/kentsmallt/polymarket-edge-scanner-lite).
