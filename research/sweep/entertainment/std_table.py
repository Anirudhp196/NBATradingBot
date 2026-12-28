"""The sweep's standard table for Entertainment / Culture / Social markets: per market type and horizon before close,
per price band, win rate against price and the return after the fee for YES / NO bought at the ask, with the
resting-bid upper bound; 90% ranges resample whole events; first vs second half by close time.
Price = YES bid / ask of the last hourly candle ending at or before T - horizon (at most 24 h stale), spread <= 6
cents, where T is the event's last close (its scheduled end): a market that closed early (e.g. "above X at any point",
reached) is used only while it was still open at that moment, so no quote is chosen with hindsight. Writes std_table.txt and std_cells.json (every cell, for the interesting-cell scan).

Run from the project folder: python3 research/sweep/entertainment/std_table.py
"""
import collections
import gzip
import json
import os
import sys

sys.path.insert(0, "research/sweep")
import common as K
sys.path.insert(0, "research/sweep/entertainment")
import fetch_candles

HERE = os.path.dirname(os.path.abspath(__file__))
AWARDS = ["Oscars", "Grammys", "Golden Globes", "Emmys", "Other awards", "TIME Person of the Year", "Eurovision / pageants"]
CHARTS = ["Spotify charts", "Billboard charts", "Netflix rankings", "YouTube views", "Album sales", "App store rank",
          "Google search rank"]
HORIZONS = [("1h", 3600), ("1d", 86400), ("3d", 3 * 86400), ("7d", 7 * 86400)]
STALE = 86400


def quote(cs, t):
    """(bid, ask) of the last candle ending at or before t, if it ended within STALE of t."""
    last = None
    for c in cs:
        if c[0] <= t:
            last = c
        else:
            break
    if last is None or t - last[0] > STALE:
        return None
    return last[1], last[2]


def rows_for(ms, cand, hz, ref, max_spread=0.06):
    out, seen, dropped = [], 0, 0
    for m in ms:
        cs = cand.get(m["ticker"])
        if not cs:
            continue
        close = K.ts(m["close"])
        t = ref[m["event"]] - hz
        if (m.get("open") and K.ts(m["open"]) > t) or close <= t:
            continue
        q = quote(cs, t)
        if not q or q[0] is None or q[1] is None or not (0 < q[0] < q[1] < 1):
            continue
        seen += 1
        if q[1] - q[0] > max_spread + 1e-9:
            dropped += 1
            continue
        maker = m["mult"] if m.get("fee_type") == "quadratic_with_maker_fees" else 0.0
        out += K.legs(q[0], q[1], 1 if m["result"] == "yes" else 0, group=m["event"], when=close, mult=m["mult"],
                      maker_mult=maker, max_spread=max_spread, type=m["type"], series=m["series"])
    return out, seen, dropped


def main():
    with open(os.path.join(HERE, "markets.json")) as f:
        ms = json.load(f)
    cand = fetch_candles.load_all()
    ref = collections.defaultdict(float)
    for m in ms:
        ref[m["event"]] = max(ref[m["event"]], K.ts(m["close"]))
    by = collections.defaultdict(list)
    for m in ms:
        if m["ticker"] in cand:
            by[m["type"]].append(m)
            # pooled groups, for power where single types are thin
            if m["type"] in AWARDS:
                by["Awards, pooled (" + ", ".join(AWARDS) + ")"].append(m)
            if m["type"] in CHARTS:
                by["Charts and rankings, pooled (" + ", ".join(CHARTS) + ")"].append(m)
            if m["type"] != "Rotten Tomatoes":
                by["Everything except Rotten Tomatoes, pooled"].append(m)
    lines, cells = [], []
    order = sorted(by, key=lambda k: -sum(m["volume"] for m in by[k]))
    for typ in order:
        for name, hz in HORIZONS:
            rows, seen, dropped = rows_for(by[typ], cand, hz, ref)
            if not rows:
                continue
            ev = len({r["group"] for r in rows})
            mids = [r["mid"] for r in rows if r["side"] == "YES taker"]
            open_share = sum(0.1 <= x <= 0.9 for x in mids) / len(mids)
            title = (f"{typ}, {name} before the event's close: {len(mids)} quotes, {ev} events ({dropped} of {seen} quotes dropped,"
                     f" spread > 6c); {100 * open_share:.0f}% of mids between 10 and 90c")
            lines.append(K.show(rows, title))
            lines.append("")
            for side in ("YES taker", "NO taker", "YES maker", "NO maker"):
                for c in K.table(rows, side):
                    cells.append(dict(c, type=typ, horizon=name))
    with open(os.path.join(HERE, "std_table.txt"), "w") as f:
        f.write("\n".join(lines))
    with open(os.path.join(HERE, "std_cells.json"), "w") as f:
        json.dump(cells, f)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
