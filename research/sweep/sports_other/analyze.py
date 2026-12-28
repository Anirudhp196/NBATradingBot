"""Step 4: score every quote. Per sport x market type x horizon: win rate against price, return after the taker fee
for YES and NO bought at the ask, the resting-bid upper bound (every bid fills), 90% ranges from resampling whole
events, first vs second half. Writes data/tables.txt (all band tables), data/cells.json (every cell) and prints the
summaries. Futures are used only once the event has resolved (at least one YES among its settled markets), so futures
whose eliminated teams settled early are not counted while the winner is still open. Single events are all kept
(an all-NO event, e.g. every spread line missing on a draw, is a real outcome).
Usage: python3 research/sweep/sports_other/analyze.py [max_spread]     (tables)
       python3 research/sweep/sports_other/analyze.py --grid            (band x sport grid, YES/NO taker, 1 h / 24 h)"""
import json, os, random, statistics, sys
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import common as K
import classify as C

SIDES = ("YES taker", "NO taker", "YES maker", "NO maker")


def thin(ms, every):
    """Every `every`-th event (by ticker hash) of a very large series, so one series does not swamp the run."""
    import hashlib
    return [m for m in ms if int(hashlib.md5(m["event_ticker"].encode()).hexdigest(), 16) % every == 0]


def build_rows(max_spread=0.06, extra_quotes=None):
    inv, mil = C.load()
    anc, offsets = C.anchors(inv, mil)
    quotes = json.load(open(os.path.join(C.DATA, "quotes.json")))
    hq = os.path.join(C.DATA, "quotes_hist.json")
    if os.path.exists(hq):
        for tk, q in json.load(open(hq)).items():
            quotes.setdefault(tk, {}).update(q)
    if extra_quotes:
        for tk, q in extra_quotes.items():
            quotes.setdefault(tk, {}).update(q)
    rows, dropped, seen = [], defaultdict(int), defaultdict(int)
    for ser, ms in inv.items():
        s = C.SERIES.get(ser, {})
        mult = float(s.get("fee_multiplier") or 1)
        maker = 1.0 if s.get("fee_type") == "quadratic_with_maker_fees" else 0.0
        resolved = {m["event_ticker"] for m in ms if m["result"] == "yes"}
        for m in ms:
            a = anc.get(m["ticker"])
            q = quotes.get(m["ticker"])
            if not a or not q:
                continue
            kind, at, how = a
            if kind == "future" and not m.get("_hist") and m["event_ticker"] not in resolved:
                continue          # eliminated entrants settle early; keep a recent future only once its winner has
                                  # settled (historical markets are all finalized, so their events are complete)
            sp, mt = C.sport(ser), C.mtype(ser, kind)
            for h, v in q.items():
                if not v or v[0] is None or v[1] is None:
                    continue
                key = (sp, mt, h)
                seen[key] += 1
                lg = K.legs(v[0], v[1], 1 if m["result"] == "yes" else 0, group=m["event_ticker"], when=at,
                            mult=mult, maker_mult=maker, max_spread=max_spread, series=ser, sport=sp, mtype=mt,
                            horizon=h, ticker=m["ticker"], vol=v[3])
                if not lg:
                    dropped[key] += 1
                rows += lg
    return rows, seen, dropped


def pooled(rows, side, boot=1000, seed=11):
    rs = [r for r in rows if r["side"] == side]
    if not rs:
        return None
    g = defaultdict(list)
    for r in rs:
        g[r["group"]].append(r)
    keys = list(g)
    rnd = random.Random(seed)
    sims = sorted(K._roi([r for k in rnd.choices(keys, k=len(keys)) for r in g[k]]) for _ in range(boot))
    return dict(n=len(rs), groups=len(keys), roi=K._roi(rs), lo=sims[50], hi=sims[949],
                win=sum(r["win"] for r in rs) / len(rs), px=sum(r["price"] for r in rs) / len(rs))


def main():
    max_spread = float(sys.argv[1]) if len(sys.argv) > 1 else 0.06
    rows, seen, dropped = build_rows(max_spread)
    by = defaultdict(list)
    for r in rows:
        by[(r["sport"], r["mtype"], r["horizon"])].append(r)
    out = []
    cells = []
    print(f"{'sport':24} {'type':22} {'hz':4} {'quotes':>6} {'drop':>5} {'events':>6}  "
          f"{'YES taker':>22}  {'NO taker':>22}  {'YES maker(ub)':>22}")
    for key in sorted(by, key=lambda k: (k[0], k[1], k[2])):
        rs = by[key]
        ev = len({r["group"] for r in rs})
        line = f"{key[0][:24]:24} {key[1][:22]:22} {key[2]:4} {seen[key]:6} {dropped[key]:5} {ev:6}  "
        for side in ("YES taker", "NO taker", "YES maker"):
            p = pooled(rs, side)
            line += f"{100 * p['roi']:+6.1f}% [{100 * p['lo']:+5.1f},{100 * p['hi']:+5.1f}]  " if p else " " * 24
        print(line)
        out.append(K.show(rs, title=f"== {key[0]} | {key[1]} | {key[2]} before | {seen[key]} quotes, {dropped[key]} "
                                     f"dropped (spread > {max_spread:.2f}), {ev} events"))
        for side in SIDES:
            for c in K.table(rs, side):
                c.update(sport=key[0], mtype=key[1], horizon=key[2])
                cells.append(c)
    with open(os.path.join(C.DATA, "tables.txt"), "w") as f:
        f.write("\n\n".join(out))
    json.dump(cells, open(os.path.join(C.DATA, "cells.json"), "w"))
    good = [c for c in cells if c["ci90"] and c["groups"] >= 30 and c["half1"] is not None and
            ((c["ci90"][0] > 0 and c["half1"] > 0 and c["half2"] > 0) or (c["ci90"][1] < 0 and c["half1"] < 0 and c["half2"] < 0))]
    print(f"\n{len(cells)} cells; {sum(1 for c in cells if c['groups'] >= 30)} with 30+ events")
    print("cells whose 90% range excludes zero, both halves agree, 30+ events:")
    for c in sorted(good, key=lambda c: -c["roi"]):
        print(f"  {c['sport'][:22]:22} {c['mtype'][:20]:20} {c['horizon']:4} {c['side']:10} {c['band']}  n={c['n']:5} "
              f"ev={c['groups']:5} px={c['avg_price']:.3f} won={100 * c['win_rate']:.1f}% roi={100 * c['roi']:+.1f}% "
              f"[{100 * c['ci90'][0]:+.1f},{100 * c['ci90'][1]:+.1f}] halves {100 * c['half1']:+.1f}/{100 * c['half2']:+.1f}")


if __name__ == "__main__" and "--grid" not in sys.argv:
    main()


def band_grid(rows, side="YES taker", horizon="1h", by="sport", min_n=20):
    """Return after the fee per price band (rows) and sport or market type (columns), for one side and horizon:
    'roi (n)'. A compact favourite-longshot view; the 90% ranges are in tables.txt."""
    rs = [r for r in rows if r["side"] == side and r["horizon"] == horizon]
    cols = sorted({r[by] for r in rs}, key=lambda c: -sum(1 for r in rs if r[by] == c))
    lines = [f"{side} at {horizon}, return after the fee (n quotes), by {by}",
             "band       " + " ".join(f"{c[:15]:>16}" for c in cols)]
    for lo, hi in K.BANDS:
        cells = []
        for c in cols:
            b = [r for r in rs if r[by] == c and lo <= r["price"] < hi]
            cells.append(f"{100 * K._roi(b):+6.1f}% ({len(b):4})" if len(b) >= min_n else " " * 16)
        lines.append(f"{lo:.2f}-{hi:.2f}  " + " ".join(f"{x:>16}" for x in cells))
    allb = []
    for c in cols:
        b = [r for r in rs if r[by] == c]
        allb.append(f"{100 * K._roi(b):+6.1f}% ({len(b):4})" if b else "")
    lines.append("all        " + " ".join(f"{x:>16}" for x in allb))
    return "\n".join(lines)


if __name__ == "__main__" and "--grid" in sys.argv:
    rows, _, _ = build_rows()
    ev = [r for r in rows if r["mtype"] != "future/award/outright"]
    for side in ("YES taker", "NO taker"):
        for hz in ("1h", "24h"):
            print(band_grid(ev, side, hz), "\n")
