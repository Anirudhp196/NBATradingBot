"""List every settled market of the busiest Mentions series (recent + historical) and save a compact copy.

Run from the project folder:  python3 research/sweep/mentions/pull_markets.py [N_SERIES]
Output: research/sweep/mentions/markets.json.gz (one record per market) and events.json.gz (timing per event).

Event timing (mention markets close early the moment the word is said; the rest close when the event ends):
  first_yes = earliest close of a market that settled YES  -> the event had started by then
  end       = latest close of a market that settled NO      -> about when the event ended
"""
import collections
import gzip
import json
import os
import sys

sys.path.insert(0, "research/sweep")
import common as K

OUT = os.path.join("research", "sweep", "mentions")
N = int(sys.argv[1]) if len(sys.argv) > 1 else 60

EARN_MIN = 200_000          # earnings-call series are many small ones: add every one with this lifetime volume
ser = [r for r in K.series_list() if r.get("category") == "Mentions"]
ser.sort(key=lambda r: -(r.get("volume") or 0))
ser = ser[:N] + [r for r in ser[N:] if "EARNINGS" in r["ticker"] and (r.get("volume") or 0) >= EARN_MIN]

recs = []
for i, s in enumerate(ser):
    ms = K.settled(s["ticker"])
    for m in ms:
        if m.get("market_type") != "binary" or m.get("result") not in ("yes", "no"):
            continue
        recs.append(dict(
            ticker=m["ticker"], event=m["event_ticker"], series=s["ticker"], mult=s.get("fee_multiplier") or 1,
            result=1 if m["result"] == "yes" else 0, open=K.ts(m["open_time"]), close=K.ts(m["close_time"]),
            created=K.ts(m["created_time"]) if m.get("created_time") else None,
            word=(m.get("custom_strike") or {}).get("Word") or m.get("yes_sub_title"),
            title=m.get("title"), rule=(m.get("rules_primary") or "")[:300],
            early=bool(m.get("can_close_early")), vol=float(m.get("volume_fp") or m.get("volume") or 0),
            hist=bool(m.get("_hist"))))
    print(f"{i + 1:3} {s['ticker']:28} {len(ms):6} markets", flush=True)

with gzip.open(os.path.join(OUT, "markets.json.gz"), "wt") as f:
    json.dump(recs, f)

ev = collections.defaultdict(list)
for r in recs:
    ev[r["event"]].append(r)
events = {}
for e, ms in ev.items():
    ys = [m["close"] for m in ms if m["result"] == 1]
    ns = [m["close"] for m in ms if m["result"] == 0]
    events[e] = dict(series=ms[0]["series"], title=ms[0]["title"], n=len(ms), n_yes=len(ys),
                     first_yes=min(ys) if ys else None, second_yes=sorted(ys)[1] if len(ys) > 1 else None,
                     end=max(ns) if ns else None, open=min(m["open"] for m in ms),
                     hist=all(m["hist"] for m in ms), vol=sum(m["vol"] for m in ms))
with gzip.open(os.path.join(OUT, "events.json.gz"), "wt") as f:
    json.dump(events, f)
print(len(recs), "markets", len(events), "events")
