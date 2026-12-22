"""Kalshi public market data (no authentication needed for reads)."""
import time
import urllib.parse

from .net import get_json

BASE = "https://api.elections.kalshi.com/trade-api/v2"


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def markets(series, status="open", ttl=45):
    out, cursor = [], ""
    for _ in range(20):
        url = f"{BASE}/markets?series_ticker={series}&status={status}&limit=1000"
        if cursor:
            url += f"&cursor={cursor}"
        d = get_json(url, ttl=ttl)
        out += d.get("markets", [])
        cursor = d.get("cursor")
        if not cursor:
            break
    return out


def rungs(series):
    """Every open 'player N+' rung in a prop series, flattened to plain numbers."""
    out = []
    for m in markets(series):
        if m.get("strike_type") != "greater" or m.get("floor_strike") is None:
            continue
        ev = m["event_ticker"]
        code = ev.split("-")[1]                      # e.g. 26DEC22DETOKC
        parts = m["ticker"].split("-")
        teams = code[7:]
        team = next((t for t in (teams[:len(teams) // 2], teams[len(teams) // 2:], teams[:3], teams[3:],
                                 teams[:2], teams[2:]) if t and len(parts) > 2 and parts[2].startswith(t)), "")
        out.append({
            "ticker": m["ticker"], "event": ev, "date_code": code[:7], "teams": teams, "team": team,
            "player": m.get("yes_sub_title", "").split(":")[0].strip(),
            "k": int(round(m["floor_strike"] + 0.5)),
            "yes_bid": _f(m.get("yes_bid_dollars")), "yes_ask": _f(m.get("yes_ask_dollars")),
            "bid_size": _f(m.get("yes_bid_size_fp")), "ask_size": _f(m.get("yes_ask_size_fp")),
            "volume": _f(m.get("volume_fp")), "oi": _f(m.get("open_interest_fp")),
            "active": m.get("status") == "active",
        })
    return out


def results(tickers):
    """ticker -> 'yes' | 'no' | '' (unsettled)."""
    out = {}
    tickers = sorted(set(tickers))
    for i in range(0, len(tickers), 20):
        q = urllib.parse.quote(",".join(tickers[i:i + 20]))
        d = get_json(f"{BASE}/markets?tickers={q}&limit=100")
        for m in d.get("markets", []):
            out[m["ticker"]] = m.get("result") or ""
        time.sleep(0.4)
    return out
