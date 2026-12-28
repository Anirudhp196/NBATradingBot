"""Order-book depth today on open Kalshi game lines: contracts offered at the best ask and within 1c / 2c of it.

Per league: the open GAME markets give the games starting in the next HOURS hours (occurrence_datetime - 3 h, exact
for NFL/NBA/NHL); for the EVENTS games starting soonest, each market type's event is listed and PER_EVENT markets
with a YES mid between 5c and 95c are read once (GET /markets/{ticker}/orderbook, no cache). Bids are listed lowest
first; YES ask = 1 - best NO bid. Appends one JSON line per market to data/depth.jsonl and prints medians.

Run from the project folder:  python3 research/sweep/sports_lines/depth.py [HOURS [LEAGUE ...]]
                              depth.py fav [LEAGUE]   heavy favourites' YES ask ladders (game markets, mid >= 93c)
                              depth.py report         medians over every saved line
"""
import json
import os
import random
import sys
import time

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402
from download import DATA  # noqa: E402

TYPES = {"NFL": ["GAME", "SPREAD", "TOTAL", "TD", "RECYDS"], "NBA": ["GAME", "SPREAD", "TOTAL"],
         "NHL": ["GAME", "SPREAD", "TOTAL"], "NCAAF": ["GAME", "SPREAD", "TOTAL"], "NCAAMB": ["GAME", "SPREAD", "TOTAL"]}
EVENTS, PER_EVENT = 2, 3
H = 3600


def asks(opp_bids):
    """Ask ladder for one side from the other side's bids (price, size), best (lowest) first."""
    return sorted(((round(1 - float(p), 4), float(s)) for p, s in opp_bids), key=lambda x: x[0])


def depth(ladder, within):
    return sum(s for p, s in ladder if p <= ladder[0][0] + within + 1e-9) if ladder else 0.0


def main():
    hours = float(sys.argv[1]) if len(sys.argv) > 1 else 48
    leagues = sys.argv[2:] or list(TYPES)
    now = time.time()
    rnd = random.Random(int(now))
    out = []
    for lg, types in TYPES.items():
        if lg not in leagues:
            continue
        d = K.kalshi("/markets", ttl=0, series_ticker=f"KX{lg}GAME", status="open", limit=1000)
        evs = {}
        for m in d.get("markets", []):
            if m.get("occurrence_datetime"):
                st = K.ts(m["occurrence_datetime"]) - 3 * H
                if now < st < now + hours * H:
                    evs[m["event_ticker"].split("-", 1)[1]] = st
        for suffix, st in sorted(evs.items(), key=lambda x: x[1])[:EVENTS]:
            for ty in types:
                ms = K.kalshi("/markets", ttl=0, event_ticker=f"KX{lg}{ty}-{suffix}", limit=200).get("markets", [])
                cand = []
                for m in ms:
                    try:
                        mid = (float(m["yes_bid_dollars"]) + float(m["yes_ask_dollars"])) / 2
                    except (TypeError, ValueError, KeyError):
                        continue
                    if 0.05 <= mid <= 0.95:
                        cand.append(m)
                for m in rnd.sample(cand, min(PER_EVENT, len(cand))):
                    ob = K.kalshi(f"/markets/{m['ticker']}/orderbook", ttl=0).get("orderbook_fp") or {}
                    ya, na = asks(ob.get("no_dollars") or []), asks(ob.get("yes_dollars") or [])
                    out.append(dict(t=int(now), league=lg, type=ty, ticker=m["ticker"], hours_to_start=round((st - now) / H, 1),
                                    yes_ask=ya[0][0] if ya else None, no_ask=na[0][0] if na else None,
                                    yes_at_best=depth(ya, 0), yes_1c=depth(ya, 0.01), yes_2c=depth(ya, 0.02),
                                    no_at_best=depth(na, 0), no_1c=depth(na, 0.01), no_2c=depth(na, 0.02),
                                    volume=float(m.get("volume_fp") or 0)))
    with open(os.path.join(DATA, "depth.jsonl"), "a") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")
    report(out)


def report(rows):
    med = lambda v: sorted(v)[len(v) // 2] if v else float("nan")
    print("league type     markets  hours to start  spread  contracts at the best ask / within 1c / 2c (medians, YES and NO pooled)")
    for key in sorted({(r["league"], r["type"]) for r in rows}):
        rs = [r for r in rows if (r["league"], r["type"]) == key]
        sp = [r["yes_ask"] - (1 - r["no_ask"]) for r in rs if r["yes_ask"] and r["no_ask"]]
        b = [r["yes_at_best"] for r in rs] + [r["no_at_best"] for r in rs]
        c1 = [r["yes_1c"] for r in rs] + [r["no_1c"] for r in rs]
        c2 = [r["yes_2c"] for r in rs] + [r["no_2c"] for r in rs]
        print(f"{key[0]:6} {key[1]:8} {len(rs):3}   {min(r['hours_to_start'] for r in rs):5.1f}-{max(r['hours_to_start'] for r in rs):5.1f} h"
              f"  {100 * med(sp):4.0f}c  {med(b):10,.0f} / {med(c1):10,.0f} / {med(c2):10,.0f}")


def favourites(league="NCAAMB", n=8, lo=0.93):
    """Order books of the soonest-starting open game markets whose YES mid is at least `lo` (heavy favourites)."""
    now = time.time()
    ms, cur = [], None
    while True:
        d = K.kalshi("/markets", ttl=0, series_ticker=f"KX{league}GAME", status="open", limit=1000, cursor=cur)
        ms += d.get("markets", [])
        cur = d.get("cursor")
        if not cur or not d.get("markets") or len(ms) >= 3000:
            break
    cand = []
    for m in ms:
        try:
            mid = (float(m["yes_bid_dollars"]) + float(m["yes_ask_dollars"])) / 2
        except (TypeError, ValueError, KeyError):
            continue
        if mid >= lo and m.get("occurrence_datetime"):
            cand.append((K.ts(m["occurrence_datetime"]) - 3 * H, m))
    out = []
    for st, m in sorted(cand, key=lambda x: x[0])[:n]:
        ob = K.kalshi(f"/markets/{m['ticker']}/orderbook", ttl=0).get("orderbook_fp") or {}
        ya = asks(ob.get("no_dollars") or [])
        out.append(dict(t=int(now), league=league, type="GAME fav", ticker=m["ticker"], hours_to_start=round((st - now) / H, 1),
                        yes_ask=ya[0][0] if ya else None, no_ask=None, yes_at_best=depth(ya, 0), yes_1c=depth(ya, 0.01),
                        yes_2c=depth(ya, 0.02), no_at_best=0, no_1c=0, no_2c=0, volume=float(m.get("volume_fp") or 0)))
        print(m["ticker"], f"{(st - now) / H:.0f} h to start", "YES ask ladder (price, contracts):", ya[:4])
    with open(os.path.join(DATA, "depth.jsonl"), "a") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")
    print(f"{len(cand)} open {league} game markets with a mid >= {lo}; read {len(out)} books")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "fav":
        favourites(*(sys.argv[2:3] or ["NCAAMB"]))
    elif len(sys.argv) > 1 and sys.argv[1] == "report":
        report([json.loads(x) for x in open(os.path.join(DATA, "depth.jsonl"))])
    else:
        main()
