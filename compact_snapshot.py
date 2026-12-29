#!/usr/bin/env python3
"""Turn a raw scanner JSON dump into a compact history snapshot.

Drops redundant fields (duplicate book lists, transaction hashes, pretty
print padding) while keeping what the dashboard and later analysis need.
Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")
HISTORY_DIR = Path("data/history")
INDEX_PATH = Path("data/index.json")

SPORTS = re.compile(
    r"\b(nba|nfl|mlb|nhl|mls|epl|ufc|ncaa|fifa|atp|wta|pga|f1|wnba|nbl|kbo|"
    r"dota|lol|valorant|cs2|csgo|iem|blast|pgl|fc)\b|"
    r"vs\.|\bvs\b|spread:|o/u |both teams|game \d|bo[135]|premier league|"
    r"la liga|serie a|bundesliga|world cup|super bowl|stanley cup|"
    r"march madness|formula 1|grand prix|big bash|counter-strike|"
    r"league of legends|esport|exact score|win on 20|"
    r"w\d{2} |itf |challenger",
    re.I,
)
GEO = re.compile(
    r"cuba|iran|israel|houthi|ukraine|russia|china|taiwan|gaza|nato|"
    r"military|strike on|ceasefire|invasion|regime|missile|nuclear|"
    r"korea|syria|yemen|lebanon|palestin|venezuela|troops|occup|"
    r"annex|taiz|hasina|bangladesh|war\b|geopolit|pentagon|hamas|"
    r"hezbollah|xi jinping|putin",
    re.I,
)
MACRO = re.compile(
    r"\bfed\b|fomc|interest rate|inflation|\bcpi\b|\bgdp\b|recession|"
    r"election|president|presidential|nominee|democrat|republican|"
    r"senate|congress|parliament|trump|biden|harris|turnout|tariff|"
    r"treasury|unemploy|ecb\b|boj\b|\bbps\b|primary|white house|"
    r"house of representatives|rate cut|rate hike|signed into law|"
    r"clarity act",
    re.I,
)
CRYPTO = re.compile(
    r"bitcoin|\bbtc\b|ethereum|\beth\b|crypto|satoshi|hyperliquid|"
    r"solana|\bsol\b|dogecoin|\bxrp\b|binance|stablecoin|usdc|usdt|"
    r"\$[0-9][0-9,]*(?:\.[0-9]+)?\s*(?:k|m)?\b.*\b(bitcoin|btc|eth|ethereum|solana)",
    re.I,
)
TECH = re.compile(
    r"musk|elon|tweet|openai|grok|apple|google|tesla|nvidia|microsoft|"
    r"amazon|\bmeta\b|\bai\b|mistral|anthropic|chatgpt|iphone|spacex|"
    r"starship|tiktok|youtube|album|movie|oscar|box office|spotify|"
    r"ornn|jensen huang|rental price|gpu",
    re.I,
)


def fnum(v: Any) -> float | None:
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def rnd(v: Any, n: int = 4) -> float | None:
    x = fnum(v)
    return None if x is None else round(x, n)


def categorize(title: str) -> str:
    text = title or ""
    if SPORTS.search(text):
        return "体育电竞"
    if GEO.search(text):
        return "国际地缘"
    if MACRO.search(text):
        return "宏观选举"
    if CRYPTO.search(text):
        return "加密货币"
    if TECH.search(text):
        return "科技人物"
    return "其他"


def snapshot_id(scanned_at: str) -> str:
    # "2026-12-28 01:07:26 PST" -> "2026-12-28T0107"
    m = re.match(r"(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})", scanned_at or "")
    if not m:
        now = datetime.now(PT)
        return now.strftime("%Y-%m-%dT%H%M")
    return f"{m.group(1)}T{m.group(2)}{m.group(3)}"


def infer_outcome_name(question: str) -> str:
    text = question or ""
    if text.lower().startswith("will "):
        return "Yes"
    if " vs" in text.lower():
        left = text.split(":")[-1]
        name = left.split(" vs")[0].strip()
        return name or "Yes"
    return "Yes"


def featured_outcome(outcomes: list[Any], prices: list[Any]) -> tuple[str, float | None]:
    names = [str(x) for x in outcomes] if outcomes else []
    nums = [fnum(x) for x in prices] if prices else []
    if names and nums and nums[0] is not None:
        return names[0], nums[0]
    if nums and nums[0] is not None:
        return "Yes", nums[0]
    return (names[0] if names else "Yes"), None


def compact_markets(raw: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(question: str, outcomes: list[Any], prices: list[Any], volume: Any, change: Any, url: str, image: str = "") -> None:
        key = (url or "") + "|" + (question or "")
        if not question or key in seen:
            return
        seen.add(key)
        outcome, prob = featured_outcome(outcomes, prices)
        row = {
            "q": question,
            "o": outcome,
            "p": rnd(prob, 4),
            "vol": rnd(volume, 2),
            "chg": rnd(change, 4),
            "cat": categorize(question),
            "url": url or "",
        }
        if image:
            row["img"] = image
        rows.append(row)

    for m in raw.get("markets") or []:
        add(
            str(m.get("question") or ""),
            m.get("outcomes") or [],
            m.get("outcome_prices") or [],
            m.get("volume_24h"),
            m.get("one_day_price_change"),
            str(m.get("url") or ""),
            str(m.get("image") or ""),
        )

    # Older raw dumps have no markets list. Rebuild from movers, books, and binary rows.
    if not rows:
        for m in raw.get("movers") or []:
            question = str(m.get("question") or "")
            add(
                question,
                [infer_outcome_name(question), "No"],
                m.get("outcome_prices") or [],
                m.get("volume_24h"),
                m.get("one_day_price_change"),
                str(m.get("url") or ""),
            )
        binary = raw.get("binary") or {}
        for group in ("largest_clob_ask_sum_gaps", "gamma_deviations", "executable_parity_breaks"):
            for m in binary.get(group) or []:
                add(
                    str(m.get("question") or ""),
                    m.get("outcomes") or ["Yes", "No"],
                    [m.get("gamma_yes"), m.get("gamma_no")],
                    m.get("volume_24h"),
                    None,
                    str(m.get("url") or ""),
                )
        for m in (raw.get("spreads") or []) + (raw.get("imbalances") or []):
            mid = fnum(m.get("mid"))
            add(
                str(m.get("question") or ""),
                [m.get("outcome") or "Yes"],
                [m.get("outcome_price") if m.get("outcome_price") is not None else mid],
                m.get("volume_24h"),
                None,
                str(m.get("url") or ""),
            )

    rows.sort(key=lambda r: -(r["vol"] or 0))
    return rows[:80]


def outcome_lookup(raw: dict[str, Any]) -> dict[str, tuple[str, float | None]]:
    found: dict[str, tuple[str, float | None]] = {}

    def remember(question: str, outcome: str, price: Any) -> None:
        if question and question not in found:
            found[question] = (outcome or "Yes", fnum(price))

    for m in raw.get("markets") or []:
        outs = m.get("outcomes") or []
        prices = m.get("outcome_prices") or []
        remember(str(m.get("question") or ""), str(outs[0]) if outs else "Yes", prices[0] if prices else None)
    binary = raw.get("binary") or {}
    for group in ("largest_clob_ask_sum_gaps", "gamma_deviations", "executable_parity_breaks"):
        for m in binary.get(group) or []:
            outs = m.get("outcomes") or ["Yes"]
            remember(str(m.get("question") or ""), str(outs[0]), m.get("gamma_yes"))
    for m in raw.get("movers") or []:
        prices = m.get("outcome_prices") or []
        question = str(m.get("question") or "")
        remember(question, infer_outcome_name(question), prices[0] if prices else None)
    return found


def image_for(raw: dict[str, Any], question: str, url: str) -> str:
    for m in raw.get("markets") or []:
        if (url and m.get("url") == url) or (question and m.get("question") == question):
            return str(m.get("image") or "")
    return ""


def compact_books(raw: dict[str, Any]) -> list[dict[str, Any]]:
    source = raw.get("imbalances") or raw.get("spreads") or []
    lookup = outcome_lookup(raw)
    rows = []
    seen: set[str] = set()
    for m in source:
        question = str(m.get("question") or "")
        url = str(m.get("url") or "")
        key = url + "|" + question
        if not question or key in seen:
            continue
        seen.add(key)
        guessed_outcome, guessed_price = lookup.get(question, ("Yes", None))
        outcome = m.get("outcome") or guessed_outcome or "Yes"
        price = m.get("outcome_price")
        if price is None:
            price = guessed_price if guessed_price is not None else m.get("mid")
        row = {
            "q": question,
            "o": str(outcome),
            "p": rnd(price, 4),
            "bid": rnd(m.get("best_bid"), 4),
            "ask": rnd(m.get("best_ask"), 4),
            "mid": rnd(m.get("mid"), 4),
            "spr": rnd(m.get("spread"), 4),
            "spr_c": rnd(m.get("spread_cents"), 2),
            "spr_pct": rnd(m.get("spread_pct_of_mid"), 2),
            "bid_usd": rnd(m.get("bid_depth_usd"), 2),
            "ask_usd": rnd(m.get("ask_depth_usd"), 2),
            "imb": rnd(m.get("imbalance"), 4),
            "vol": rnd(m.get("volume_24h"), 2),
            "cat": categorize(question),
            "url": url,
        }
        image = image_for(raw, question, url)
        if image:
            row["img"] = image
        rows.append(row)
    return rows


def compact_trades(raw: dict[str, Any], limit: int = 40) -> list[dict[str, Any]]:
    rows = []
    for t in (raw.get("trades") or [])[:limit]:
        title = str(t.get("title") or "")
        row = {
            "q": title,
            "o": str(t.get("outcome") or ""),
            "side": str(t.get("side") or ""),
            "px": rnd(t.get("price"), 4),
            "usd": rnd(t.get("usd_notional"), 2),
            "t": t.get("timestamp_pst") or "",
            "cat": categorize(title),
            "url": str(t.get("url") or ""),
        }
        image = image_for(raw, title, str(t.get("url") or ""))
        if image:
            row["img"] = image
        rows.append(row)
    return rows


def compact_movers(raw: dict[str, Any], limit: int = 20) -> list[dict[str, Any]]:
    rows = []
    for m in (raw.get("movers") or [])[:limit]:
        question = str(m.get("question") or "")
        prices = m.get("outcome_prices") or []
        outcome, prob = featured_outcome(["Yes", "No"], prices)
        row = {
            "q": question,
            "o": outcome,
            "p": rnd(prob, 4),
            "chg": rnd(m.get("one_day_price_change"), 4),
            "vol": rnd(m.get("volume_24h"), 2),
            "cat": categorize(question),
            "url": str(m.get("url") or ""),
        }
        image = image_for(raw, question, str(m.get("url") or ""))
        if image:
            row["img"] = image
        rows.append(row)
    return rows


def compact_negrisk(raw: dict[str, Any], limit: int = 12) -> list[dict[str, Any]]:
    rows = []
    for m in (raw.get("negrisk") or [])[:limit]:
        event = str(m.get("event") or "")
        rows.append({
            "q": event,
            "sum_yes": rnd(m.get("sum_yes"), 4),
            "dev": rnd(m.get("deviation"), 4),
            "legs": m.get("legs_included"),
            "incomplete": bool(m.get("incomplete_group")),
            "vol": rnd(m.get("volume_24h"), 2),
            "cat": categorize(event),
            "url": str(m.get("url") or ""),
        })
    return rows


def compact(raw: dict[str, Any]) -> dict[str, Any]:
    scanned_at = str(raw.get("scanned_at_pst") or "")
    markets = compact_markets(raw)
    books = compact_books(raw)
    trades = compact_trades(raw)
    meta = raw.get("trade_meta") or {}
    return {
        "v": 1,
        "id": snapshot_id(scanned_at),
        "scanned_at": scanned_at,
        "tz": "America/Los_Angeles",
        "markets_pulled": raw.get("markets_pulled"),
        "events_pulled": raw.get("events_pulled"),
        "books_returned": raw.get("clob_books_returned"),
        "trade_window": {
            "start": meta.get("window_start_pst"),
            "end": meta.get("window_end_pst"),
            "min_cash": meta.get("min_cash_filter"),
        },
        "markets": markets,
        "books": books,
        "trades": trades,
        "movers": compact_movers(raw),
        "negrisk": compact_negrisk(raw),
    }


def validate_raw(raw: dict[str, Any]) -> list[str]:
    errors = []
    if not isinstance(raw, dict):
        return ["raw snapshot is not an object"]
    if int(raw.get("markets_pulled") or 0) < 20:
        errors.append("too few Gamma markets; scan looks empty or blocked")
    books = raw.get("imbalances") or raw.get("spreads") or []
    usable_books = [
        b for b in books
        if fnum(b.get("best_bid")) is not None and fnum(b.get("best_ask")) is not None
    ]
    if len(usable_books) < 8:
        errors.append("too few CLOB order books; scan looks empty or blocked")
    trades = raw.get("trades") or []
    if len(trades) < 1:
        errors.append("no large trades returned; Data API may have failed")
    if raw.get("trade_meta", {}).get("error"):
        errors.append("Data API trades failed: " + str(raw["trade_meta"]["error"]))
    fatal = [
        e for e in (raw.get("errors") or [])
        if "Gamma /markets failed" in str(e) or "Gamma /events failed" in str(e)
    ]
    errors.extend(fatal)
    return errors


def validate_compact(snap: dict[str, Any]) -> list[str]:
    errors = []
    if len(snap.get("markets") or []) < 8:
        errors.append("compact snapshot has too few markets")
    if len(snap.get("books") or []) < 8:
        errors.append("compact snapshot has too few order books")
    if len(snap.get("trades") or []) < 1:
        errors.append("compact snapshot has no trades")
    if not snap.get("scanned_at"):
        errors.append("compact snapshot missing scanned_at")
    return errors


def write_index(history_dir: Path, index_path: Path) -> dict[str, Any]:
    entries = []
    for path in sorted(history_dir.glob("*.json")):
        try:
            snap = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        entries.append({
            "id": snap.get("id") or path.stem,
            "file": path.name,
            "scanned_at": snap.get("scanned_at"),
            "markets": len(snap.get("markets") or []),
            "books": len(snap.get("books") or []),
            "trades": len(snap.get("trades") or []),
        })
    entries.sort(key=lambda e: e.get("id") or "", reverse=True)
    index = {
        "updated_at": datetime.now(PT).strftime("%Y-%m-%d %H:%M:%S %Z"),
        "tz": "America/Los_Angeles",
        "count": len(entries),
        "snapshots": entries,
    }
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return index


def main() -> int:
    ap = argparse.ArgumentParser(description="Compact a raw Polymarket scan into history")
    ap.add_argument("--in", dest="src", required=True, help="raw scanner JSON")
    ap.add_argument("--out", dest="dst", default="", help="compact output path; default data/history/<id>.json")
    ap.add_argument("--history-dir", default=str(HISTORY_DIR))
    ap.add_argument("--index", default=str(INDEX_PATH))
    ap.add_argument("--validate", action="store_true", help="fail if the scan is empty or blocked")
    ap.add_argument("--no-index", action="store_true")
    args = ap.parse_args()

    raw = json.loads(Path(args.src).read_text(encoding="utf-8"))
    if args.validate:
        problems = validate_raw(raw)
        if problems:
            print("Scan validation failed:", file=sys.stderr)
            for p in problems:
                print("  - " + p, file=sys.stderr)
            return 2

    snap = compact(raw)
    if args.validate:
        problems = validate_compact(snap)
        if problems:
            print("Compact validation failed:", file=sys.stderr)
            for p in problems:
                print("  - " + p, file=sys.stderr)
            return 2

    history_dir = Path(args.history_dir)
    history_dir.mkdir(parents=True, exist_ok=True)
    dst = Path(args.dst) if args.dst else history_dir / f"{snap['id']}.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(snap, ensure_ascii=False, separators=(",", ":"))
    dst.write_text(payload, encoding="utf-8")
    print(f"Wrote {dst} ({len(payload.encode('utf-8'))} bytes) id={snap['id']}")

    if not args.no_index:
        index = write_index(history_dir, Path(args.index))
        print(f"Updated {args.index} ({index['count']} snapshots)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
