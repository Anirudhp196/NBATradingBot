"""How much a whole multi-outcome event costs at the ask: sum of YES asks over the outcomes of one mutually exclusive
event (soccer home/tie/away, golf and race winners, esports match winners, futures), at each horizon. A fair book sums
to 1.00; above that is what a taker of every outcome pays. Also: return of buying the event's favourite vs the rest.
Only events with every market quoted (two-sided, any spread) at that horizon. Usage: python3 .../overround.py"""
import json, os, statistics, sys
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import common as K
import classify as C

ME = {"game/match winner", "tournament winner", "race winner", "round leader", "future/award/outright",
      "doubles match winner", "advance/series", "correct/exact score"}


def main():
    inv, mil = C.load()
    anc, _ = C.anchors(inv, mil)
    quotes = {}
    for f in ("quotes.json", "quotes_hist.json"):
        p = os.path.join(C.DATA, f)
        if os.path.exists(p):
            quotes.update(json.load(open(p)))
    hinv = os.path.join(C.DATA, "inventory_hist.json")
    if os.path.exists(hinv):
        for s, ms in json.load(open(hinv)).items():
            inv.setdefault(s + " (hist)", ms)
            a2, _ = C.anchors({s: ms}, mil)
            anc.update(a2)
    out = defaultdict(list)          # (sport, type, horizon) -> [sum of asks, sum of bids, n outcomes]
    fav = defaultdict(list)
    for ser, ms in inv.items():
        base = ser.replace(" (hist)", "")
        ev = defaultdict(list)
        for m in ms:
            ev[m["event_ticker"]].append(m)
        for et, mm in ev.items():
            if not any(m["result"] == "yes" for m in mm) or sum(m["result"] == "yes" for m in mm) != 1:
                continue      # mutually exclusive, resolved events only
            a = anc.get(mm[0]["ticker"])
            if not a:
                continue
            mt = C.mtype(base, a[0])
            if mt not in ME:
                continue
            hs = set().union(*[set(quotes.get(m["ticker"], {})) for m in mm])
            for h in hs:
                qs = [quotes.get(m["ticker"], {}).get(h) for m in mm]
                if any(not q or q[0] is None or q[1] is None for q in qs):
                    continue
                key = (C.sport(base), mt, h)
                out[key].append((sum(q[1] for q in qs), sum(q[0] for q in qs), len(qs)))
                i = max(range(len(qs)), key=lambda j: qs[j][1])
                fav[key].append((qs[i][1], 1 if mm[i]["result"] == "yes" else 0, qs[i][1] - qs[i][0]))
    print(f"{'sport':24} {'type':22} {'hz':4} {'events':>6} {'outcomes':>8} {'sum asks':>9} {'sum bids':>9}   "
          f"favourite: n, avg ask, won, return at ask after fee")
    for key in sorted(out):
        v = out[key]
        if len(v) < 10:
            continue
        f = fav[key]
        fr = [x for x in f if x[2] <= 0.06]
        roi = (sum(x[1] for x in fr) - sum(x[0] + K.taker_fee(x[0]) for x in fr)) / sum(x[0] + K.taker_fee(x[0]) for x in fr) if fr else None
        print(f"{key[0][:24]:24} {key[1][:22]:22} {key[2]:4} {len(v):6} {statistics.median(x[2] for x in v):8.0f} "
              f"{statistics.median(x[0] for x in v):9.3f} {statistics.median(x[1] for x in v):9.3f}   "
              f"{len(fr):5} {statistics.mean(x[0] for x in fr) if fr else 0:.3f} "
              f"{100 * statistics.mean(x[1] for x in fr) if fr else 0:5.1f}% {100 * roi if roi is not None else 0:+6.1f}%")


if __name__ == "__main__":
    main()
