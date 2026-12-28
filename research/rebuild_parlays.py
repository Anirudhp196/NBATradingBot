"""Rebuild one night's disciplined and matchup parlays after the fact, for a night the loop did not run.

    python3 research/rebuild_parlays.py 20261225

Same rules and choice code as the nightly log (bot/safe.py, bot/matchup.py), at the time the loop would have
logged them (45 minutes before the first tip), with these stand-ins for what is gone:
- Kalshi prices: the 1-minute candle ending at or before that time (yes_ask / yes_bid close).
- Polymarket US prices: /v1/price-history, the hourly point at or before that time (`longPrice` is the best ask,
  `shortPrice` 1 - the best bid; checked against live books 2026-12-26). There is no depth in the history, so the
  legs are priced at the best ask, not the ~12-contract book walk the live log uses: a thin best ask makes a leg
  look cheaper than it was.
- Game spreads: the DraftKings line ESPN keeps on each game (data/nba_box.json `odds`).
- Rosters are today's (ESPN serves no past roster) and injury tags are NOT applied: today's tags are not that
  night's. A chosen player who did not play voids the parlay, as in the live rule.
Output: data/rebuilt_parlays_YYYYMMDD.json, rows in the live files' format with "rebuilt": true, scored from
ESPN box scores. Reads only.
"""
import datetime as dt
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bot import box, espn, matchup, safe                  # noqa: E402
from bot import config as C                               # noqa: E402
from bot import polymarket_us as pm                       # noqa: E402
from bot.net import DATA, get_json                        # noqa: E402

K = "https://api.elections.kalshi.com/trade-api/v2"
G = C.POLYMARKET_US_GATEWAY
CFG = C.SPORTS["nba"]


def _pace():
    time.sleep(0.4)


def games_of(day8):
    """ESPN's games that day, set back to 'pre' with the spread ESPN kept."""
    odds = {g["id"]: g.get("odds") or {} for g in box.load()}
    out = []
    for g in espn.slate(CFG, day8):
        o = odds.get(g["id"], {})
        sp = f"{o['fav']} -{o['spread']}" if o.get("spread") is not None and o.get("fav") else ""
        out.append(dict(g, state="pre", spread=sp))
    return out


# ---------- Kalshi ----------
def kalshi_quotes(tickers, at):
    """ticker -> (ask, bid) from the last candle ending at or before `at`; hourly first to narrow, then 1-minute."""
    def last(ts, period, span, batch):
        out = {}
        for i in range(0, len(ts), batch):
            chunk = ts[i:i + batch]
            d = get_json(f"{K}/markets/candlesticks?market_tickers={','.join(chunk)}&start_ts={at - span}"
                         f"&end_ts={at}&period_interval={period}", ttl=30 * 86400)
            _pace()
            for mk in d.get("markets", []):
                cs = [c for c in mk.get("candlesticks", []) if c["end_period_ts"] <= at
                      and (c.get("yes_ask") or {}).get("close_dollars") and (c.get("yes_bid") or {}).get("close_dollars")]
                if cs:
                    c = cs[-1]
                    out[mk["market_ticker"]] = (float(c["yes_ask"]["close_dollars"]), float(c["yes_bid"]["close_dollars"]))
        return out
    hourly = last(tickers, 60, 12 * 3600, 50)
    near = [t for t, (a, _) in hourly.items() if 0.80 <= a <= 0.995]
    exact = last(near, 1, 6 * 3600, 5)
    return {**{t: hourly[t] for t in near}, **exact}, hourly    # a market with no 1-minute candle keeps its hourly quote


def kalshi_legs(players, games, day8, at):
    code = dt.datetime.strptime(day8, "%Y%m%d").strftime("%y%b%d").upper()
    rungs = []
    for stat in C.SAFE["stats"]:
        series = CFG["stats"][stat]["series"]
        for g in games:
            teams = "".join(CFG["alias"].get(g[s]["abbr"], g[s]["abbr"]) for s in ("away", "home"))
            d = get_json(f"{K}/markets?event_ticker={series}-{code}{teams}&limit=1000", ttl=30 * 86400)
            _pace()
            for m in d.get("markets", []):
                if m.get("strike_type") != "greater" or m.get("floor_strike") is None:
                    continue
                p = safe._match(players, m.get("yes_sub_title", "").split(":")[0].strip())
                if p and p["game_id"] == g["id"]:
                    rungs.append((stat, m, p))
    quotes, _ = kalshi_quotes(sorted({m["ticker"] for _, m, _ in rungs}), at)
    S, out = C.SAFE, []
    for stat, m, p in rungs:
        if m["ticker"] not in quotes:
            continue
        ask, bid = quotes[m["ticker"]]
        if not bid or not (S["min_price"] <= ask <= S["max_price"]) or ask - bid > S["max_spread_c"] + 1e-9:
            continue
        k = int(round(m["floor_strike"] + 0.5))
        out.append(dict(p, venue="kalshi", stat=stat, k=k, price=ask, bid=bid, ref=m["ticker"],
                        label=f"{p['player']} {k}+ {CFG['stats'][stat]['label']}"))
    return out, len(rungs)


# ---------- Polymarket US ----------
def pm_event(g, day):
    slug = f"nba-{g['away']['abbr'].lower()}-{g['home']['abbr'].lower()}-{day}"
    d = get_json(f"{G}/v1/events/slug/{slug}", ttl=30 * 86400)
    return slug, d.get("event", d).get("markets", [])


_hist = {}


def pm_quote(slug, at):
    """(ask, bid) of the hourly point at or before `at`, or None."""
    if slug not in _hist:
        d = get_json(f"{G}/v1/price-history?symbol={slug}&timestamp.startTimestamp={at - 6 * 3600}"
                     f"&timestamp.endTimestamp={at}&fidelity=60", ttl=30 * 86400)
        time.sleep(0.15)
        pts = [h for h in d.get("history", []) if h["timestamp"] <= at and h.get("longPrice") is not None]
        _hist[slug] = (pts[-1]["longPrice"], 1 - pts[-1]["shortPrice"]) if pts else None
    return _hist[slug]


def values(games_before, aid, stat):
    return [sum(p[c] for c in safe.COLS[stat]) for g in games_before for t in g["teams"] for p in t["players"]
            if p["id"] == aid]


def pm_legs(players, games, day, at, before):
    """Each eligible player's lines, highest first; lines he cleared in under 60% of games are skipped unread
    (they price far below 90c), and the scan stops at the first line above 98c (lower lines cost more)."""
    S, by_type = C.SAFE, {CFG["stats"][s]["pm"]: s for s in C.SAFE["stats"]}
    out, read = [], 0
    for g in games:
        _, markets = pm_event(g, day)
        lines = {}
        for m in markets:
            stat, name = by_type.get(m.get("sportsMarketType")), (m.get("metadata") or {}).get("playerName")
            if not stat or not name or m.get("line") is None:
                continue
            p = safe._match(players, name)
            if p and p["game_id"] == g["id"]:
                lines.setdefault((p["aid"], stat), []).append((int(round(m["line"])), m["slug"], p))
        for (aid, stat), ls in lines.items():
            vals = values(before, aid, stat)
            for k, slug, p in sorted(ls, key=lambda x: -x[0]):
                if not vals or sum(v >= k for v in vals) / len(vals) < 0.6:
                    continue
                q = pm_quote(slug, at)
                read += 1
                if not q:
                    continue
                ask, bid = q
                if ask > S["max_price"]:
                    break
                if S["min_price"] <= ask and ask - bid <= S["max_spread_c"] + 1e-9:
                    out.append(dict(p, venue="polymarket_us", stat=stat, k=k, price=ask, bid=bid, ref=slug,
                                    label=f"{p['player']} {k}+ {CFG['stats'][stat]['label']}"))
    return out, read


# ---------- the matchup check, with the same stand-ins ----------
def matchup_night(games, day, at):
    evs = [{"slug": f"nba-{g['away']['abbr'].lower()}-{g['home']['abbr'].lower()}-{day}", "startDate": g["start"]}
           for g in games]

    def open_again(url, ttl=None):                   # the markets are closed now; they were open that morning
        d = get_json(url, ttl=30 * 86400)
        for m in d.get("event", d).get("markets", []):
            m["closed"] = False
        return d
    saved = (espn.slate, pm.events, matchup.get_json, safe.pm_depth, C.MATCHUP["skip_injury_tag"])
    espn.slate = lambda cfg, *a, **k: games
    pm.events = lambda league: evs
    matchup.get_json = open_again
    safe.pm_depth = lambda ln, need: (pm_quote(ln["ref"], at) or (None,))[0]
    C.MATCHUP["skip_injury_tag"] = False
    try:
        b = matchup.build(at)
    finally:
        espn.slate, pm.events, matchup.get_json, safe.pm_depth, C.MATCHUP["skip_injury_tag"] = saved
    return b


def main(day8):
    day = f"{day8[:4]}-{day8[4:6]}-{day8[6:]}"
    games = games_of(day8)
    first = min(dt.datetime.fromisoformat(g["start"].replace("Z", "+00:00")).timestamp() for g in games)
    at = int(first - C.PAPER_LOG_BEFORE_MIN * 60)
    prev = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).strftime("%Y%m%d")
    yesterday = {g[s]["abbr"] for g in espn.slate(CFG, prev) for s in ("away", "home")}
    allbox = box.load()
    before = [g for g in allbox if g["date"] < day]
    C.SAFE["skip_injury_tag"] = False
    players, notes = safe.players_tonight(at, games, box.form(allbox, day), yesterday)
    eligible = len({p["aid"] for p in players.values()})
    print(f"{day}: {len(games)} games, logged as of {dt.datetime.fromtimestamp(at, safe.ET):%H:%M} ET; "
          f"{eligible} eligible players; skipped: {notes['skipped_games'] or 'none'}")

    rows = []
    kl, nk = kalshi_legs(players, games, day8, at)
    pl, npm = pm_legs(players, games, day, at, before)
    print(f"kalshi: {nk} rungs of eligible players, {len(kl)} in 90-98c; polymarket: {npm} lines read, {len(pl)} in 90-98c")
    for venue, cands in (("kalshi", kl), ("polymarket_us", pl)):
        picks = safe.choose(cands)
        got = [safe._entry(day, venue, p, at) for p in picks]
        if not got:
            got = [{"id": f"{day}:{venue}:none", "day": day, "venue": venue, "status": "none", "legs": [],
                    "logged_at": dt.datetime.fromtimestamp(at, dt.timezone.utc).isoformat(timespec="seconds"),
                    "note": f"no parlay met the recipe ({eligible} eligible players)"}]
        rows += [dict(r, kind="disciplined") for r in got]

    b = matchup_night(games, day, at)
    rows += [dict(r, kind_of="matchup") for r in matchup.entries(b, at)]
    stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    for r in rows:
        r.update(rebuilt=True, rebuilt_at=stamp)
    path = os.path.join(DATA, f"rebuilt_parlays_{day8}.json")
    safe.save(rows, path)
    rows = safe.settle(path)

    for r in rows:
        if r.get("kind") == "night":
            for c in r["checked"]:
                print(f"  matchup {c['team']} vs {c['opp']}: {c.get('player', '-')}: {c.get('why') or 'qualifies'}")
            continue
        what = "matchup " + r["kind"] if r.get("kind_of") == "matchup" else "disciplined " + r["venue"]
        if not r["legs"]:
            print(f"{what}: {r.get('note')}")
            continue
        legs = "; ".join(f"{l['label']} @ {l['price']:.2f} (had {l.get('actual')})" for l in r["legs"])
        print(f"{what}: {r['status']} {r.get('pnl', 0):+.2f}  price {r['price']:.3f}  {legs}")
    print(f"saved {path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "20261225")
