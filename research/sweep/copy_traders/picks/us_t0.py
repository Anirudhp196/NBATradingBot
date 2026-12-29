"""Step 5: for every market a copy was priced in, is it listed on Polymarket US (../usmatch.check, public data)?

Usage: python3 research/sweep/copy_traders/picks/us_t0.py [PERIOD ...]
Output: data/picks/us.json {condition_id: {"event", "market", "how", "us"}} (shared by every period)
"""
import sys

from cfgp import PERIODS, load, rpath, save
import usmatch


def main():
    want = sys.argv[1:] or [p[0] for p in PERIODS]
    out = load(rpath("us.json"), {})
    todo = {}
    for label, _, _ in PERIODS:
        if label not in want:
            continue
        for r in load(rpath(f"copies_{label}.json"), []):
            if r["cond"] not in out:
                todo[r["cond"]] = r
    print("markets", len(todo), file=sys.stderr)
    for i, (c, r) in enumerate(todo.items()):
        info = dict(r.get("info") or {})
        try:
            out[c] = usmatch.check(info.get("event_slug") or r.get("event"), r.get("title"), info)
        except Exception as e:
            out[c] = {"event": None, "market": None, "how": f"error {e}"}
        if i % 200 == 0:
            print(i, len(todo), file=sys.stderr)
            save(rpath("us.json"), out)
    save(rpath("us.json"), out)
    print("matched", sum(1 for v in out.values() if v.get("market")), "of", len(out))


if __name__ == "__main__":
    main()
