"""Step 1: list settled markets of the busiest series in the long-dated categories (reads only, public endpoints).

Categories: Politics, Elections, Economics, World, Health, Science and Technology, Companies, Transportation, Social.
For each category the top-N series by lifetime volume (N below) are listed with K.settled (recent /markets plus
/historical/markets). Compact records go to research/sweep/long_dated/markets.json.gz.

Run from the project folder:
  /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 research/sweep/long_dated/collect_markets.py
"""
import gzip
import json
import os
import sys
import time

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
TOP_N = {"Elections": 60, "Politics": 60, "Economics": 22, "Science and Technology": 17, "Companies": 9,
         "Health": 6, "World": 6, "Social": 5, "Transportation": 4}   # trimmed: ~3 requests/s shared by ten helpers
# Data-release series always included for question (c), whatever their rank.
DATA_SERIES = ["KXFEDDECISION", "KXFED", "KXCPIYOY", "KXCPI", "KXCPICORE", "KXCPICOREYOY", "KXPAYROLLS", "KXGDP",
               "KXU3", "KXAAAGASD", "KXAAAGASW", "KXAAAGASM", "KXDIESELD", "KXDIESELW", "KXTSAW", "KXTSA",
               "KXJOBLESSCLAIMS", "KXPCECORE", "KX30YMORTW", "KXFRM", "KXECONSTATCPIYOY", "KXECONSTATCPI",
               "KXCBDECISIONJAPAN", "KXCBDECISIONCANADA", "KXCBDECISIONEU", "KXCBDECISIONENGLAND", "KXTRUMPAPPROVE",
               "KXEGGS", "KXUSGASCPI", "KXMTA"]
KEEP = ("ticker", "event_ticker", "open_time", "close_time", "expected_expiration_time", "latest_expiration_time",
        "settlement_ts", "occurrence_datetime", "result", "can_close_early", "volume_fp", "market_type", "title",
        "yes_sub_title", "strike_type", "settlement_value_dollars", "expiration_value", "status")


def main():
    allser = K.series_list()
    chosen = {}
    for cat, n in TOP_N.items():
        xs = sorted([x for x in allser if x["category"] == cat and float(x.get("volume") or 0) > 0],
                    key=lambda x: -float(x.get("volume") or 0))[:n]
        for x in xs:
            chosen[x["ticker"]] = x
    byt = {x["ticker"]: x for x in allser}
    for t in DATA_SERIES:
        if t in byt:
            chosen[t] = byt[t]
    print(f"{len(chosen)} series", flush=True)
    out = []
    t0 = time.time()
    for i, (t, x) in enumerate(sorted(chosen.items(), key=lambda kv: -float(kv[1].get("volume") or 0))):
        try:
            ms = K.settled(t)
        except Exception as e:  # a series the API refuses is skipped, not fatal
            print("skip", t, e, flush=True)
            continue
        for m in ms:
            r = {k: m.get(k) for k in KEEP}
            r.update(series=t, category=x["category"], fee_type=x.get("fee_type"), mult=x.get("fee_multiplier"),
                     frequency=x.get("frequency"), hist=bool(m.get("_hist")))
            out.append(r)
        if i % 25 == 0:
            print(f"{i} {t} {len(ms)} total {len(out)} {time.time() - t0:.0f}s", flush=True)
            save(out)
    save(out)
    print("saved", len(out))


def save(out):
    path = os.path.join(HERE, "markets.json.gz")
    with gzip.open(path + ".tmp", "wt") as f:
        json.dump(out, f)
    os.replace(path + ".tmp", path)


if __name__ == "__main__":
    main()
