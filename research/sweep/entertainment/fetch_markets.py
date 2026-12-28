"""Settled markets of the busiest Entertainment / Culture / Social series (all Rotten Tomatoes series), saved compactly
to research/sweep/entertainment/markets.json. Reads only, through research/sweep/common.py.

Run from the project folder: python3 research/sweep/entertainment/fetch_markets.py
"""
import collections
import json
import os
import sys

sys.path.insert(0, "research/sweep")
sys.path.insert(0, "research/sweep/entertainment")
import common as K
import mtypes

HERE = os.path.dirname(os.path.abspath(__file__))
PER_TYPE = 10           # busiest series per type (all of them for Rotten Tomatoes)
MIN_VOL = 100_000       # skip series that never traded much


def pick():
    by = collections.defaultdict(list)
    for s in mtypes.scope():
        if (s["volume"] or 0) >= MIN_VOL:
            by[mtypes.kind(s["ticker"])].append(s)
    out = []
    for k, ss in by.items():
        ss.sort(key=lambda s: -s["volume"])
        out += ss if k == "Rotten Tomatoes" else ss[:PER_TYPE if k != "Other" else 15]
    return out


def main():
    series = pick()
    print(len(series), "series")
    rows = []
    for i, s in enumerate(series):
        try:
            ms = K.settled(s["ticker"])
        except Exception as e:
            print("fail", s["ticker"], e)
            continue
        for m in ms:
            if m.get("result") not in ("yes", "no"):
                continue
            rows.append(dict(ticker=m["ticker"], event=m["event_ticker"], series=s["ticker"], type=mtypes.kind(s["ticker"]),
                             mult=s.get("fee_multiplier") or 1, fee_type=s.get("fee_type"),
                             open=m.get("open_time"), close=m.get("close_time"), exp=m.get("expected_expiration_time"),
                             settle=m.get("settlement_ts"), result=m["result"], strike=m.get("floor_strike"),
                             strike_type=m.get("strike_type"), cap=m.get("cap_strike"), value=m.get("expiration_value"),
                             sub=m.get("yes_sub_title") or m.get("subtitle"), title=m.get("title"),
                             volume=float(m.get("volume_fp") or m.get("volume") or 0), hist=bool(m.get("_hist")),
                             early=m.get("can_close_early")))
        if i % 20 == 0:
            print(i, s["ticker"], len(ms), len(rows), flush=True)
    with open(os.path.join(HERE, "markets.json"), "w") as f:
        json.dump(rows, f)
    c = collections.Counter(r["type"] for r in rows)
    h = collections.Counter(r["type"] for r in rows if r["hist"])
    for k, n in c.most_common():
        print(f"{k:34} {n:6} markets, {h[k]:6} historical")


if __name__ == "__main__":
    main()
