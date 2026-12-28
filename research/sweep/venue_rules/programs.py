"""Kalshi incentive programs from the public Trade API (GET /incentive_programs, no auth), every status.
Saves programs.json.gz (raw) and prints a summary: count and reward by type, by series, reward per market per day,
target sizes and discount factors. period_reward and max_reward_per_account are in centi-cents (1/10,000 $).
Reads only. Run from the project folder: python3 research/sweep/venue_rules/programs.py"""
import collections
import gzip
import json
import os
import sys

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def fetch(status):
    out, cur = [], None
    while True:
        d = K.kalshi("/incentive_programs", ttl=6 * 3600, status=status, limit=10000, cursor=cur)
        out += d.get("incentive_programs", [])
        cur = d.get("next_cursor")
        if not cur or not d.get("incentive_programs"):
            return out


def main():
    progs, seen = [], set()
    for st in ("active", "upcoming", "closed", "paid_out"):
        for p in fetch(st):
            if p["id"] in seen:
                continue
            seen.add(p["id"])
            p["_status"] = st
            progs.append(p)
    with gzip.open(os.path.join(HERE, "programs.json.gz"), "wt") as f:
        json.dump(progs, f)
    print(f"{len(progs)} programs")
    print("by status/type:", collections.Counter((p["_status"], p["incentive_type"]) for p in progs).most_common())
    print("descriptions:", collections.Counter(p.get("incentive_description") for p in progs).most_common(20))

    def days(p):
        return max((K.ts(p["end_date"]) - K.ts(p["start_date"])) / 86400, 1 / 24)

    for typ in sorted({p["incentive_type"] for p in progs}):
        ps = [p for p in progs if p["incentive_type"] == typ]
        tot = sum(p["period_reward"] for p in ps) / 1e4
        print(f"\n== {typ}: {len(ps)} programs, ${tot:,.0f} in all; start {min(p['start_date'] for p in ps)[:10]} "
              f"to end {max(p['end_date'] for p in ps)[:10]}")
        rpd = sorted(p["period_reward"] / 1e4 / days(p) for p in ps)
        q = lambda a, x: a[min(int(x * len(a)), len(a) - 1)]
        print(f"  $ per market per day: median {q(rpd, .5):.2f}, p10 {q(rpd, .1):.2f}, p90 {q(rpd, .9):.2f}, max {rpd[-1]:.2f}")
        print("  target sizes:", collections.Counter(p.get("target_size_fp") for p in ps).most_common(8))
        print("  discount bps:", collections.Counter(p.get("discount_factor_bps") for p in ps).most_common(8))
        print("  max per account:", collections.Counter(p.get("max_reward_per_account") for p in ps).most_common(5))
        by = collections.defaultdict(lambda: [0, 0.0, set()])
        for p in ps:
            b = by[p.get("series_ticker") or p["market_ticker"]]
            b[0] += 1
            b[1] += p["period_reward"] / 1e4
            b[2].add(p["_status"])
        print("  top series by reward:")
        for s, (n, r, sts) in sorted(by.items(), key=lambda t: -t[1][1])[:25]:
            print(f"    {s:28} {n:5} programs  ${r:10,.0f}  {sorted(sts)}")
        # reward per day that is live now (active only)
        act = [p for p in ps if p["_status"] == "active"]
        if act:
            print(f"  active now: {len(act)} programs, ${sum(p['period_reward'] / 1e4 / days(p) for p in act):,.0f} per day in all")


if __name__ == "__main__":
    main()
