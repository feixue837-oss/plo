#!/usr/bin/env python3
"""Copy the static dashboard and compact history into dist/ for GitHub Pages."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
DATA = ROOT / "data"


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the static Polymarket dashboard")
    ap.add_argument("--out", default=str(ROOT / "dist"))
    args = ap.parse_args()
    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SITE, out)
    dest_data = out / "data"
    if dest_data.exists():
        shutil.rmtree(dest_data)
    shutil.copytree(DATA, dest_data)

    index_path = dest_data / "index.json"
    if not index_path.exists():
        print("missing data/index.json", file=sys.stderr)
        return 1
    index = json.loads(index_path.read_text(encoding="utf-8"))
    snaps = index.get("snapshots") or []
    if not snaps:
        print("no snapshots to publish", file=sys.stderr)
        return 1
    latest = dest_data / "history" / snaps[0]["file"]
    if not latest.exists():
        print(f"missing latest snapshot {latest}", file=sys.stderr)
        return 1
    print(f"Built {out} with {len(snaps)} snapshots; latest={snaps[0]['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
