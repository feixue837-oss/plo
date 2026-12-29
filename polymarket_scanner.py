#!/usr/bin/env python3
"""Reusable read-only Polymarket scanner.

Pulls active markets/events from the Gamma API, order books from the CLOB API,
and recent trades from the Data API v2. Flags:
  - binary YES/NO parity breaks (Gamma outcomePrices and CLOB bids/asks)
  - negRisk multi-outcome YES sums away from 1.00
  - largest 24h price movers among liquid markets
  - wide CLOB spreads
  - order-book USD depth imbalances
  - largest recent trades by USD notional

Standard library only. No keys, no orders.

Examples:
  python3 /workspace/polymarket_scanner.py
  python3 /workspace/polymarket_scanner.py --json /workspace/polymarket_scan/latest.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
DATA_TRADES = "https://data-api.polymarket.com/v2/trades"
PT = ZoneInfo("America/Los_Angeles")
UA = "polymarket-observer-scanner/1.0"


def http_json(url: str, payload: Any = None, timeout: float = 20.0) -> Any:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"User-Agent": UA, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="GET" if data is None else "POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def jload(v: Any) -> list[Any]:
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        try:
            x = json.loads(v)
            return x if isinstance(x, list) else []
        except json.JSONDecodeError:
            return []
    return []


def fnum(v: Any) -> float | None:
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def event_slug(m: dict[str, Any]) -> str:
    evs = m.get("events") or []
    if evs and isinstance(evs[0], dict) and evs[0].get("slug"):
        return str(evs[0]["slug"])
    return str(m.get("slug") or "")


def event_url(slug: str) -> str:
    return f"https://polymarket.com/event/{slug}" if slug else ""


def pst(ts: int | float | None) -> str | None:
    if ts is None:
        return None
    t = float(ts)
    if t > 1e12:
        t /= 1000.0
    return datetime.fromtimestamp(t, PT).strftime("%Y-%m-%d %H:%M:%S %Z")


def levels(book: dict[str, Any], side: str) -> list[tuple[float, float]]:
    out = []
    for x in book.get(side) or []:
        p, s = fnum(x.get("price")), fnum(x.get("size"))
        if p is None or s is None or s <= 0:
            continue
        out.append((p, s))
    if side == "bids":
        out.sort(key=lambda t: -t[0])
    else:
        out.sort(key=lambda t: t[0])
    return out


def fetch_books(token_ids: list[str]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    books: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    uniq = []
    seen = set()
    for t in token_ids:
        if t and t not in seen:
            seen.add(t)
            uniq.append(t)
    for i in range(0, len(uniq), 80):
        chunk = uniq[i : i + 80]
        try:
            data = http_json(f"{CLOB}/books", [{"token_id": t} for t in chunk], timeout=25)
        except Exception as exc:
            errors.append(f"POST /books failed for {len(chunk)} tokens: {type(exc).__name__}: {exc}")
            continue
        if not isinstance(data, list):
            errors.append("POST /books returned a non-list payload")
            continue
        for b in data:
            aid = str(b.get("asset_id") or "")
            if aid:
                books[aid] = b
    missing = [t for t in uniq if t not in books]
    if missing:
        errors.append(f"CLOB books missing for {len(missing)} of {len(uniq)} requested tokens")
    return books, errors


def best_bid_ask(book: dict[str, Any] | None) -> tuple[float | None, float | None]:
    if not book:
        return None, None
    bids, asks = levels(book, "bids"), levels(book, "asks")
    return (bids[0][0] if bids else None), (asks[0][0] if asks else None)


def depth_near(book: dict[str, Any], band: float = 0.05) -> dict[str, Any]:
    bids, asks = levels(book, "bids"), levels(book, "asks")
    bb = bids[0][0] if bids else None
    ba = asks[0][0] if asks else None
    mid = (bb + ba) / 2.0 if bb is not None and ba is not None else None
    bid_usd = sum(p * s for p, s in bids if bb is not None and p >= bb - band)
    ask_usd = sum(p * s for p, s in asks if ba is not None and p <= ba + band)
    bid5 = sum(p * s for p, s in bids[:5])
    ask5 = sum(p * s for p, s in asks[:5])
    return {
        "best_bid": bb,
        "best_ask": ba,
        "mid": mid,
        "spread": (ba - bb) if bb is not None and ba is not None else None,
        "bid_depth_usd_5c": bid_usd,
        "ask_depth_usd_5c": ask_usd,
        "bid_depth_usd_top5": bid5,
        "ask_depth_usd_top5": ask5,
    }


def scan_binary(markets: list[dict[str, Any]], books: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rows = []
    gamma_off = 0
    checked = 0
    for m in markets:
        outs = [str(x) for x in jload(m.get("outcomes"))]
        prices = jload(m.get("outcomePrices"))
        toks = [str(x) for x in jload(m.get("clobTokenIds"))]
        if len(outs) != 2 or len(toks) < 2:
            continue
        checked += 1
        p0 = fnum(prices[0]) if len(prices) > 0 else None
        p1 = fnum(prices[1]) if len(prices) > 1 else None
        gamma_sum = (p0 + p1) if p0 is not None and p1 is not None else None
        if gamma_sum is not None and abs(gamma_sum - 1.0) > 0.005:
            gamma_off += 1
        yb, ya = best_bid_ask(books.get(toks[0]))
        nb, na = best_bid_ask(books.get(toks[1]))
        ask_sum = (ya + na) if ya is not None and na is not None else None
        bid_sum = (yb + nb) if yb is not None and nb is not None else None
        buy_both_edge = (1.0 - ask_sum) if ask_sum is not None else None
        sell_both_edge = (bid_sum - 1.0) if bid_sum is not None else None
        rows.append({
            "question": m.get("question"),
            "outcomes": outs,
            "gamma_yes": p0,
            "gamma_no": p1,
            "gamma_sum": None if gamma_sum is None else round(gamma_sum, 6),
            "yes_bid": yb,
            "yes_ask": ya,
            "no_bid": nb,
            "no_ask": na,
            "clob_ask_sum": None if ask_sum is None else round(ask_sum, 6),
            "clob_bid_sum": None if bid_sum is None else round(bid_sum, 6),
            "buy_both_edge": None if buy_both_edge is None else round(buy_both_edge, 6),
            "sell_both_edge": None if sell_both_edge is None else round(sell_both_edge, 6),
            "volume_24h": fnum(m.get("volume24hr")),
            "url": event_url(event_slug(m)),
            "neg_risk": bool(m.get("negRisk")),
        })
    executable = [
        r for r in rows
        if (r["buy_both_edge"] is not None and r["buy_both_edge"] > 0.002)
        or (r["sell_both_edge"] is not None and r["sell_both_edge"] > 0.002)
    ]
    executable.sort(key=lambda r: -max(r["buy_both_edge"] or -9, r["sell_both_edge"] or -9))
    gamma_devs = [r for r in rows if r["gamma_sum"] is not None and abs(r["gamma_sum"] - 1.0) > 0.005]
    gamma_devs.sort(key=lambda r: -abs(r["gamma_sum"] - 1.0))
    with_books = [r for r in rows if r["clob_ask_sum"] is not None or r["clob_bid_sum"] is not None]
    widest_ask = sorted(
        [r for r in rows if r["clob_ask_sum"] is not None],
        key=lambda r: -abs(r["clob_ask_sum"] - 1.0),
    )[:8]
    return {
        "binary_markets_checked": checked,
        "gamma_sum_off_by_more_than_0_005": gamma_off,
        "gamma_deviations": gamma_devs[:8],
        "executable_parity_breaks": executable[:8],
        "largest_clob_ask_sum_gaps": widest_ask,
        "books_available_for": len(with_books),
    }


def leg_status(m: dict[str, Any]) -> str:
    if m.get("closed"):
        return "closed"
    if not m.get("active"):
        return "inactive"
    prices = jload(m.get("outcomePrices"))
    if m.get("negRiskOther") and (not prices or fnum(prices[0]) is None):
        return "other_unpriced"
    if not prices or fnum(prices[0]) is None:
        return "unpriced"
    if m.get("acceptingOrders") is False:
        return "not_accepting_orders"
    return "active"


def scan_negrisk(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for ev in events:
        if not ev.get("negRisk"):
            continue
        included = []
        excluded = []
        for m in ev.get("markets") or []:
            status = leg_status(m)
            name = m.get("groupItemTitle") or m.get("question")
            if status != "active":
                excluded.append({
                    "name": name,
                    "status": status,
                    "negRiskOther": bool(m.get("negRiskOther")),
                })
                continue
            prices = jload(m.get("outcomePrices"))
            included.append({
                "name": name,
                "yes": fnum(prices[0]),
                "bid": fnum(m.get("bestBid")),
                "ask": fnum(m.get("bestAsk")),
                "negRiskOther": bool(m.get("negRiskOther")),
            })
        if len(included) < 3:
            continue
        sum_yes = sum(x["yes"] for x in included)
        asks = [x["ask"] for x in included]
        bids = [x["bid"] for x in included]
        sum_asks = sum(asks) if all(a is not None for a in asks) else None
        sum_bids = sum(bids) if all(b is not None for b in bids) else None
        other_excluded = [x for x in excluded if x["negRiskOther"]]
        incomplete = bool(other_excluded) or any(
            x["status"] in ("inactive", "unpriced", "other_unpriced", "not_accepting_orders") for x in excluded
        )
        rows.append({
            "event": ev.get("title"),
            "slug": ev.get("slug"),
            "url": event_url(str(ev.get("slug") or "")),
            "neg_risk_augmented": ev.get("negRiskAugmented"),
            "legs_included": len(included),
            "legs_excluded": len(excluded),
            "excluded_other": len(other_excluded),
            "excluded_closed": sum(1 for x in excluded if x["status"] == "closed"),
            "excluded_inactive": sum(1 for x in excluded if x["status"] == "inactive"),
            "sum_yes": round(sum_yes, 4),
            "deviation": round(sum_yes - 1.0, 4),
            "sum_gamma_asks": None if sum_asks is None else round(sum_asks, 4),
            "sum_gamma_bids": None if sum_bids is None else round(sum_bids, 4),
            "buy_all_edge": None if sum_asks is None else round(1.0 - sum_asks, 4),
            "sell_all_edge": None if sum_bids is None else round(sum_bids - 1.0, 4),
            "volume_24h": fnum(ev.get("volume24hr")),
            "incomplete_group": incomplete,
            "note": (
                "Inactive, unpriced, or Other legs were excluded, so a YES sum below 1.00 can reflect missing probability mass rather than an executable gap."
                if incomplete else None
            ),
        })
    rows.sort(key=lambda r: -abs(r["deviation"]))
    return rows


def summarize_markets(markets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for m in markets:
        outs = [str(x) for x in jload(m.get("outcomes"))]
        prices = [fnum(x) for x in jload(m.get("outcomePrices"))]
        rows.append({
            "question": m.get("question"),
            "outcomes": outs,
            "outcome_prices": prices,
            "best_bid": fnum(m.get("bestBid")),
            "best_ask": fnum(m.get("bestAsk")),
            "volume_24h": fnum(m.get("volume24hr")),
            "one_day_price_change": fnum(m.get("oneDayPriceChange")),
            "url": event_url(event_slug(m)),
            "neg_risk": bool(m.get("negRisk")),
            "image": m.get("icon") or m.get("image") or "",
        })
    return rows


def scan_movers(markets: list[dict[str, Any]], min_vol: float) -> list[dict[str, Any]]:
    rows = []
    for m in markets:
        vol = fnum(m.get("volume24hr")) or 0.0
        chg = fnum(m.get("oneDayPriceChange"))
        if vol < min_vol or chg is None:
            continue
        prices = jload(m.get("outcomePrices"))
        rows.append({
            "question": m.get("question"),
            "one_day_price_change": chg,
            "abs_change": abs(chg),
            "outcome_prices": prices,
            "best_bid": fnum(m.get("bestBid")),
            "best_ask": fnum(m.get("bestAsk")),
            "volume_24h": vol,
            "url": event_url(event_slug(m)),
        })
    rows.sort(key=lambda r: -r["abs_change"])
    return rows


def select_book_markets(markets: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    picked = []
    for m in markets:
        if not m.get("enableOrderBook", True):
            continue
        prices = jload(m.get("outcomePrices"))
        p = fnum(prices[0]) if prices else None
        bid, ask = fnum(m.get("bestBid")), fnum(m.get("bestAsk"))
        if bid is not None and ask is not None:
            mid = (bid + ask) / 2.0
        else:
            mid = p
        if mid is None or mid < 0.03 or mid > 0.97:
            continue
        toks = [str(x) for x in jload(m.get("clobTokenIds"))]
        if not toks:
            continue
        picked.append(m)
        if len(picked) >= n:
            break
    return picked


def scan_spreads_imbalances(selected: list[dict[str, Any]], books: dict[str, dict[str, Any]]):
    rows = []
    missing = 0
    for m in selected:
        toks = [str(x) for x in jload(m.get("clobTokenIds"))]
        book = books.get(toks[0]) if toks else None
        if not book:
            missing += 1
            continue
        d = depth_near(book, 0.05)
        if d["best_bid"] is None or d["best_ask"] is None or d["mid"] is None:
            missing += 1
            continue
        mid = d["mid"]
        spread = d["spread"]
        bid_usd = d["bid_depth_usd_5c"]
        ask_usd = d["ask_depth_usd_5c"]
        ratio = (bid_usd / ask_usd) if ask_usd > 0 else None
        imb = ((bid_usd - ask_usd) / (bid_usd + ask_usd)) if (bid_usd + ask_usd) > 0 else None
        ratio5 = (d["bid_depth_usd_top5"] / d["ask_depth_usd_top5"]) if d["ask_depth_usd_top5"] > 0 else None
        outs = [str(x) for x in jload(m.get("outcomes"))]
        prices = jload(m.get("outcomePrices"))
        rows.append({
            "question": m.get("question"),
            "outcome": outs[0] if outs else None,
            "outcomes": outs,
            "outcome_price": fnum(prices[0]) if prices else None,
            "best_bid": d["best_bid"],
            "best_ask": d["best_ask"],
            "mid": round(mid, 4),
            "spread": None if spread is None else round(spread, 4),
            "spread_cents": None if spread is None else round(spread * 100.0, 2),
            "spread_pct_of_mid": None if spread is None or mid <= 0 else round(100.0 * spread / mid, 2),
            "bid_depth_usd": round(bid_usd, 2),
            "ask_depth_usd": round(ask_usd, 2),
            "bid_ask_depth_ratio": None if ratio is None else round(ratio, 4),
            "imbalance": None if imb is None else round(imb, 4),
            "bid_depth_usd_top5": round(d["bid_depth_usd_top5"], 2),
            "ask_depth_usd_top5": round(d["ask_depth_usd_top5"], 2),
            "top5_bid_ask_ratio": None if ratio5 is None else round(ratio5, 4),
            "volume_24h": fnum(m.get("volume24hr")),
            "url": event_url(event_slug(m)),
            "book_timestamp_pst": pst(fnum(book.get("timestamp"))),
        })
    spreads = sorted(rows, key=lambda r: (-(r["spread"] or 0), -(r["volume_24h"] or 0)))
    imbs = sorted(rows, key=lambda r: -abs(r["imbalance"] or 0))
    return spreads, imbs, missing


def scan_trades(limit: int, min_cash: float):
    q = urllib.parse.urlencode({
        "limit": limit,
        "filter_type": "CASH",
        "filter_amount": min_cash,
    })
    meta: dict[str, Any] = {
        "endpoint": f"{DATA_TRADES}?{q}",
        "v1_note": "Data API v1 /trades returned HTTP 410 (retired); this scanner uses /v2/trades.",
    }
    try:
        payload = http_json(f"{DATA_TRADES}?{q}", timeout=20)
    except Exception as exc:
        meta["error"] = f"{type(exc).__name__}: {exc}"
        return [], meta
    data = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(data, list):
        meta["error"] = "unexpected trades payload"
        return [], meta
    rows = []
    for t in data:
        size = fnum(t.get("size"))
        price = fnum(t.get("price"))
        if size is None or price is None:
            continue
        slug = t.get("event_slug") or ""
        rows.append({
            "title": t.get("title"),
            "outcome": t.get("outcome"),
            "side": t.get("side"),
            "price": price,
            "size": size,
            "usd_notional": round(size * price, 4),
            "timestamp": t.get("timestamp"),
            "timestamp_pst": pst(t.get("timestamp")),
            "event_slug": slug,
            "url": event_url(str(slug)),
            "transaction_hash": t.get("transaction_hash"),
        })
    rows.sort(key=lambda r: -r["usd_notional"])
    stamps = [r["timestamp"] for r in rows if isinstance(r["timestamp"], (int, float))]
    if stamps:
        meta["window_start_pst"] = pst(min(stamps))
        meta["window_end_pst"] = pst(max(stamps))
        meta["window_seconds"] = max(stamps) - min(stamps)
    meta["trades_returned"] = len(rows)
    meta["min_cash_filter"] = min_cash
    return rows, meta


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only Polymarket anomaly scanner")
    ap.add_argument("--markets", type=int, default=100)
    ap.add_argument("--events", type=int, default=50)
    ap.add_argument("--books", type=int, default=36, help="top active markets by 24h volume to inspect, after dropping mid <0.03 or >0.97")
    ap.add_argument("--min-mover-vol", type=float, default=50000)
    ap.add_argument("--trade-limit", type=int, default=200)
    ap.add_argument("--trade-min-cash", type=float, default=5000, help="minimum trade cash notional; v2 filter_type=CASH. 1000 with limit 200 only covers about the latest hour.")
    ap.add_argument("--top", type=int, default=6)
    ap.add_argument("--json", dest="json_out", default="")
    args = ap.parse_args()

    t0 = time.time()
    errors: list[str] = []
    mq = urllib.parse.urlencode({"active": "true", "closed": "false", "order": "volume24hr", "ascending": "false", "limit": args.markets})
    eq = urllib.parse.urlencode({"active": "true", "closed": "false", "order": "volume24hr", "ascending": "false", "limit": args.events})

    markets: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=3) as pool:
        fm = pool.submit(http_json, f"{GAMMA}/markets?{mq}")
        fe = pool.submit(http_json, f"{GAMMA}/events?{eq}")
        ft = pool.submit(scan_trades, args.trade_limit, args.trade_min_cash)
        try:
            markets = fm.result()
            if not isinstance(markets, list):
                errors.append("Gamma /markets did not return a list")
                markets = []
        except Exception as exc:
            errors.append(f"Gamma /markets failed: {type(exc).__name__}: {exc}")
            markets = []
        try:
            events = fe.result()
            if not isinstance(events, list):
                errors.append("Gamma /events did not return a list")
                events = []
        except Exception as exc:
            errors.append(f"Gamma /events failed: {type(exc).__name__}: {exc}")
            events = []
        trades, trade_meta = ft.result()
    if trade_meta.get("error"):
        errors.append("Data API trades failed: " + str(trade_meta["error"]))

    selected = select_book_markets(markets, args.books)
    token_ids: list[str] = []
    for m in selected:
        token_ids.extend(str(x) for x in jload(m.get("clobTokenIds"))[:2])
    for m in markets:
        outs = jload(m.get("outcomes"))
        toks = jload(m.get("clobTokenIds"))
        if len(outs) == 2 and len(toks) >= 2:
            token_ids.extend(str(x) for x in toks[:2])

    books, book_errors = fetch_books(token_ids)
    errors.extend(book_errors)

    binary = scan_binary(markets, books)
    negrisk = scan_negrisk(events)
    movers = scan_movers(markets, args.min_mover_vol)
    spreads, imbs, missing_books = scan_spreads_imbalances(selected, books)

    scanned_at = datetime.now(PT).strftime("%Y-%m-%d %H:%M:%S %Z")
    snap = {
        "scanned_at_pst": scanned_at,
        "elapsed_sec": round(time.time() - t0, 2),
        "markets_pulled": len(markets),
        "events_pulled": len(events),
        "book_markets_selected": len(selected),
        "book_markets_missing": missing_books,
        "clob_books_returned": len(books),
        "errors": errors,
        "markets": summarize_markets(markets),
        "binary": binary,
        "negrisk": negrisk,
        "movers": movers,
        "spreads": spreads,
        "imbalances": imbs,
        "trades": trades,
        "trade_meta": trade_meta,
    }

    print(f"Polymarket scanner | {scanned_at} | markets={len(markets)} events={len(events)} books_selected={len(selected)} elapsed={snap['elapsed_sec']}s")
    if errors:
        print("Notes/errors:")
        for e in errors:
            print(f"  - {e}")

    print("\n[binary YES+NO]")
    print(
        "  checked={checked} gamma_sum_off={off} books_available={books_n} executable_breaks={breaks}".format(
            checked=binary["binary_markets_checked"],
            off=binary["gamma_sum_off_by_more_than_0_005"],
            books_n=binary["books_available_for"],
            breaks=len(binary["executable_parity_breaks"]),
        )
    )
    for r in binary["executable_parity_breaks"][: args.top]:
        print(
            "  BREAK ask_sum={a} bid_sum={b} buy_edge={be} sell_edge={se} | {q} | {u}".format(
                a=r["clob_ask_sum"], b=r["clob_bid_sum"], be=r["buy_both_edge"], se=r["sell_both_edge"],
                q=r["question"], u=r["url"],
            )
        )
    for r in binary["largest_clob_ask_sum_gaps"][: args.top]:
        print(
            "  ask_sum={a} bid_sum={b} gamma_sum={g} vol={v} | {q} | {u}".format(
                a=r["clob_ask_sum"], b=r["clob_bid_sum"], g=r["gamma_sum"], v=r["volume_24h"],
                q=r["question"], u=r["url"],
            )
        )

    print("\n[negRisk YES sums, largest |deviation|]")
    for r in negrisk[: args.top]:
        print(
            "  legs={legs} excl={ex} other_excl={oe} incomplete={inc} sumYES={sy:.4f} dev={dev:+.4f} asks={asks} bids={bids} vol={vol} | {ev} | {u}".format(
                legs=r["legs_included"], ex=r["legs_excluded"], oe=r["excluded_other"], inc=r["incomplete_group"],
                sy=r["sum_yes"], dev=r["deviation"], asks=r["sum_gamma_asks"], bids=r["sum_gamma_bids"],
                vol=r["volume_24h"], ev=r["event"], u=r["url"],
            )
        )

    print("\n[24h movers, volume24hr >= {v:.0f}]".format(v=args.min_mover_vol))
    for r in movers[: args.top]:
        print(
            "  chg={c:+.4f} vol={v:.0f} prices={p} | {q} | {u}".format(
                c=r["one_day_price_change"], v=r["volume_24h"], p=r["outcome_prices"], q=r["question"], u=r["url"]
            )
        )

    print("\n[wide CLOB spreads]")
    for r in spreads[: args.top]:
        print(
            "  spread={s} ({c}c, {pct}% of mid) bid={b} ask={a} mid={m} vol={v} | {q} | {u}".format(
                s=r["spread"], c=r["spread_cents"], pct=r["spread_pct_of_mid"], b=r["best_bid"], a=r["best_ask"],
                m=r["mid"], v=r["volume_24h"], q=r["question"], u=r["url"],
            )
        )

    print("\n[order book imbalances, within 5c of best bid/ask]")
    for r in imbs[: args.top]:
        print(
            "  imbal={i} bid_usd={bd} ask_usd={ad} ratio={rt} mid={m} top5_bid_usd={b5} top5_ask_usd={a5} | {q} | {u}".format(
                i=r["imbalance"], bd=r["bid_depth_usd"], ad=r["ask_depth_usd"], rt=r["bid_ask_depth_ratio"],
                m=r["mid"], b5=r["bid_depth_usd_top5"], a5=r["ask_depth_usd_top5"], q=r["question"], u=r["url"],
            )
        )

    print("\n[largest recent trades]")
    print("  " + json.dumps(trade_meta, ensure_ascii=False))
    for r in trades[: args.top]:
        print(
            "  usd={usd:,.2f} {side} {out} @ {px} size={sz} {ts} | {title} | {u}".format(
                usd=r["usd_notional"], side=r["side"], out=r["outcome"], px=r["price"], sz=r["size"],
                ts=r["timestamp_pst"], title=r["title"], u=r["url"],
            )
        )

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(snap, f, indent=2)
        print("\nWrote " + args.json_out)
    return 0 if markets or events else 1


if __name__ == "__main__":
    sys.exit(main())
