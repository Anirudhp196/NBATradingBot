"""Step 3: choose the leaders of each period from ranks_{PERIOD}.json (information before T0 only).

- monthly: top 20 by position PnL over the 30 days before T0 (the first 10 of them are the top-10 group).
- alltime: top 20 by position PnL from the start of the wallet's series to T0.
Both among active pool wallets: 10+ fills and $1,000+ traded in the 30 days before T0 (a retired account is not
followed). There is no past leaderboard, so "all time" ranks only wallets active in that month's large markets.

Usage: python3 research/sweep/copy_traders/picks/choose_leaders.py
Output: picks/leaders.json {PERIOD: {"monthly": [...20 wallets in rank order], "alltime": [...], "n_active": n}}
"""
from cfgp import MIN_FILLS, MIN_VOL, N_TOP, PERIODS, hpath, load, rpath, save


def main():
    out = {}
    for label, t0, _ in PERIODS:
        r = load(rpath(f"ranks_{label}.json"))
        if not r:
            print(label, "no ranks")
            continue
        act = [x for x in r.values() if (x.get("n_sel") or 0) >= MIN_FILLS and (x.get("vol_sel") or 0) >= MIN_VOL]
        mo = sorted([x for x in act if x.get("pnl_sel") is not None], key=lambda x: -x["pnl_sel"])[:N_TOP]
        al = sorted([x for x in act if x.get("pnl_all") is not None], key=lambda x: -x["pnl_all"])[:N_TOP]
        out[label] = {"monthly": [x["wallet"] for x in mo], "alltime": [x["wallet"] for x in al],
                      "n_active": len(act), "n_ranked": len(r)}
        print(label, "active", len(act), "of", len(r), "| overlap of the two top 20s:",
              len(set(out[label]["monthly"]) & set(out[label]["alltime"])))
        for g, xs in (("monthly", mo), ("alltime", al)):
            for i, x in enumerate(xs):
                print(f"  {g:7} {i + 1:2} {x['wallet']}  30-day {x['pnl_sel'] or 0:>13,.0f}  all-time {x['pnl_all'] or 0:>14,.0f}"
                      f"  fills 30 d {x['n_sel'] or 0:>8,.0f}")
    save(hpath("leaders.json"), out)


if __name__ == "__main__":
    main()
