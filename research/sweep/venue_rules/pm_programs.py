"""Polymarket US liquidity incentive programs from the public gateway (GET https://gateway.polymarket.us/v1/incentives,
no key; the documented host api.polymarket.us answered 401 without one on 2026-12-25). Saves pm_programs.json.gz and
prints reward pools by program, subcategory and period. rewardPool is USD for the time period and, per
polymarket.us/rewards (read 2026-12-25), "shared across the program's markets": it repeats on every market of a program,
so sum it once per program (the per-subcategory table below repeats it per market, an upper bound only).
Reads only. Run from the project folder."""
import collections
import gzip
import json
import os
import sys
import urllib.parse

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://gateway.polymarket.us/v1/incentives"


def fetch():
    out, tok = [], None
    while True:
        q = {"page_size": 1000}
        if tok:
            q["page_token"] = tok
        d = K.get(BASE + "?" + urllib.parse.urlencode(q), ttl=6 * 3600)
        out += d.get("programs", [])
        tok = d.get("nextPageToken")
        if not tok or not d.get("programs"):
            return out


def main():
    progs = fetch()
    with gzip.open(os.path.join(HERE, "pm_programs.json.gz"), "wt") as f:
        json.dump(progs, f)
    rows = [dict(slug=p["marketSlug"], cat=p.get("category"), sub=p.get("subcategory"), start_ev=p.get("eventStartTime"),
                 **tp) for p in progs for tp in p.get("timePeriods", [])]
    print(f"{len(progs)} markets, {len(rows)} market-periods, {len({r['programId'] for r in rows})} programs")
    print("types:", collections.Counter(r["programType"] for r in rows).most_common())
    print("status:", collections.Counter(r.get("status") for r in rows).most_common())
    by = collections.defaultdict(lambda: [0, 0.0, set()])
    for r in rows:
        if r.get("status") != "active":
            continue
        b = by[(r["sub"], r["period"])]
        b[0] += 1
        b[1] += r.get("rewardPool") or 0
        b[2].add(r["programId"])
    tot = sum(v[1] for v in by.values())
    pools = {}
    for r in rows:
        if r.get("status") == "active":
            pools[r["programId"]] = (r.get("rewardPool") or 0, r["period"])
    per = collections.Counter()
    for v, pr in pools.values():
        per[pr] += v
    print(f"active programs: {len(pools)}, pools summed once per program ${sum(v for v, _ in pools.values()):,.0f} "
          f"by period {dict(per)}")
    print(f"(summing the pool on every market instead, an overcount: ${tot:,.0f})")
    for (sub, per), (n, s, ids) in sorted(by.items(), key=lambda t: -t[1][1])[:45]:
        print(f"  {str(sub):14} {per:12} {n:6} markets  ${s:9,.0f}  ${s / n:7.2f}/market  {len(ids)} programs")
    nba = [r for r in rows if "nba" in r["programId"]]
    print("\nNBA programs:")
    c = collections.defaultdict(lambda: [0, 0.0, set(), set()])
    for r in nba:
        b = c[r["programId"]]
        b[0] += 1
        b[1] += r.get("rewardPool") or 0
        b[2].add((r.get("targetSize"), r.get("discountFactor"), r.get("maxSpread")))
        b[3].add(r.get("status"))
    for pid, (n, s, pars, st) in sorted(c.items(), key=lambda t: -t[1][1])[:30]:
        print(f"  {pid:45} {n:5} mkts  ${s:8,.0f}  ${s / n:6.2f}/mkt  {sorted(pars, key=str)[:2]} {sorted(st)}")


if __name__ == "__main__":
    main()
