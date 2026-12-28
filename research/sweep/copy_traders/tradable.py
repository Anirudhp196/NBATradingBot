"""Step 5: for every market the backtest copied, is it listed on Polymarket US (usmatch.check)? Output us.json."""
import sys

from cfg import load, save
import usmatch


def main():
    rows = load("copies.json")
    out = load("us.json", {})
    todo = {}
    for r in rows:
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
            print(i, file=sys.stderr)
            save("us.json", out)
    save("us.json", out)


if __name__ == "__main__":
    main()
