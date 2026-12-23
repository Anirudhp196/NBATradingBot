"""Polymarket US public market data (gateway.polymarket.us, no key), matched to Kalshi rungs.

Player props there are "N+" ladders like Kalshi's: market `line` N means N or more, which
is Kalshi's floor_strike N - 0.5. Prices are YES-dollar strings; buying NO costs
1 - best bid, the same convention the slate uses for Kalshi.

One request per game returns every market with its best bid and ask (3-4 MB), so the
response is cached for config.POLYMARKET_TTL_S; shorten that before routing orders there.
Sizes are not in it; a take order is immediate-or-cancel, so an unknown size can only
fill less, never more.
"""
import datetime as dt

from . import config as C
from .espn import norm
from .net import get_json


def _ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def _px(q):
    return float(q["value"]) if q and q.get("value") not in (None, "") else None


def events(league):
    return get_json(f"{C.POLYMARKET_US_GATEWAY}/v2/leagues/{league}/events?limit=50", ttl=300).get("events", [])


def find_event(evs, game, alias):
    """Polymarket event for an ESPN game: same start time, and a slug naming one of the teams."""
    start = _ts(game["start"])
    same = [e for e in evs if e.get("startDate") and abs(_ts(e["startDate"]) - start) < 60]
    if len(same) <= 1:
        return same[0] if same else None
    names = {alias.get(game[s]["abbr"], game[s]["abbr"]).lower() for s in ("away", "home")}
    names |= {game[s]["abbr"].lower() for s in ("away", "home")}
    hit = [e for e in same if any(f"-{n}-" in e["slug"] + "-" for n in names)]
    return hit[0] if len(hit) == 1 else None


def _name_keys(name):
    words = [w for w in (norm(x) for x in name.split()) if w]
    return norm(name), (words[-1] + words[0][:1]) if len(words) > 1 else norm(name)


def ladder(event_slug, stats_cfg):
    """{(full name key, stat, k) and (surname+initial key, stat, k): quote} for one game's player props."""
    d = get_json(f"{C.POLYMARKET_US_GATEWAY}/v1/events/slug/{event_slug}", ttl=C.POLYMARKET_TTL_S)
    by_type = {s["pm"]: k for k, s in stats_cfg.items() if s.get("pm")}
    full, short, dup = {}, {}, set()
    for m in d.get("event", d).get("markets", []):
        stat = by_type.get(m.get("sportsMarketType"))
        name = (m.get("metadata") or {}).get("playerName")
        if not stat or not name or m.get("line") is None or m.get("closed") or not m.get("active", True):
            continue
        q = {"market": m["slug"], "bid": _px(m.get("bestBidQuote")), "ask": _px(m.get("bestAskQuote")),
             "tick": m.get("orderPriceMinTickSize", 0.01), "min_qty": m.get("minimumTradeQty", 1)}
        f, s = _name_keys(name)
        k = int(round(m["line"]))
        full[(f, stat, k)] = q
        if (s, stat, k) in short:
            dup.add((s, stat, k))
        short[(s, stat, k)] = q
    for key in dup:                       # two players share surname and initial: use full names only
        short.pop(key, None)
    return full, short


def quote(lad, player, stat, k, side):
    """Polymarket price to buy `side` of "player k+ stat", in the slate's terms, or None."""
    full, short = lad
    f, s = _name_keys(player)
    q = full.get((f, stat, k)) or short.get((s, stat, k))
    if not q or q["bid"] is None or q["ask"] is None:
        return None
    if side == "yes":
        price, bid = q["ask"], q["bid"]
    else:
        price, bid = round(1 - q["bid"], 4), round(1 - q["ask"], 4)
    return {"market": q["market"], "price": price, "best_bid": bid, "spread": round(q["ask"] - q["bid"], 4)}
