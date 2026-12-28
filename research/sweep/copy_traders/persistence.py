"""Does a wallet's PnL in the 30 days before T0 predict its own PnL in the five weeks after? (ranks.json, all active
pool wallets: 10+ fills and $1,000+ traded in the selection window). Prints a table by selection-window PnL group."""
import random

from cfg import load


def spearman(x, y):
    def rk(v):
        o = sorted(range(len(v)), key=lambda i: v[i])
        r = [0] * len(v)
        for k, i in enumerate(o):
            r[i] = k
        return r
    a, b = rk(x), rk(y)
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((p - ma) * (q - mb) for p, q in zip(a, b))
    va = sum((p - ma) ** 2 for p in a) ** .5
    vb = sum((q - mb) ** 2 for q in b) ** .5
    return cov / va / vb


def main():
    r = load("ranks.json")
    act = [x for x in r.values() if (x.get("n_sel") or 0) >= 10 and (x.get("vol_sel") or 0) >= 1000
           and x.get("pnl_sel") is not None and x.get("pnl_fol") is not None]
    act.sort(key=lambda x: -x["pnl_sel"])
    n = len(act)
    print(f"{n} active wallets; Spearman(PnL before, PnL after) = {spearman([x['pnl_sel'] for x in act], [x['pnl_fol'] for x in act]):+.3f}")
    vol = [x for x in act if (x.get("vol_fol") or 0) > 0]
    rv = [x["pnl_fol"] / x["vol_fol"] for x in vol]
    print(f"among the {len(vol)} that traded after T0, Spearman(PnL before, PnL after per $ traded) = "
          f"{spearman([x['pnl_sel'] for x in vol], rv):+.3f}")
    print("| Wallets ranked by PnL in the 30 days before T0 | Wallets | Their PnL before (sum) | Their PnL T0-T1 (sum) | Median T0-T1 | Up in T0-T1 | T0-T1 PnL per $ traded | 90% range |")
    print("|---|---|---|---|---|---|---|---|")
    rnd = random.Random(3)
    cuts = [("top 20", 0, 20), ("21-100", 20, 100), ("101-500", 100, 500), ("top 10%", 0, n // 10),
            ("middle 80%", n // 10, n - n // 10), ("bottom 10%", n - n // 10, n)]
    for name, a, b in cuts:
        g = act[a:b]
        s0 = sum(x["pnl_sel"] for x in g)
        s1 = sum(x["pnl_fol"] for x in g)
        med = sorted(x["pnl_fol"] for x in g)[len(g) // 2]
        up = sum(1 for x in g if x["pnl_fol"] > 0)
        v = sum(max(x.get("vol_fol") or 0, 0) for x in g)
        sims = []
        for _ in range(2000):
            s = rnd.choices(g, k=len(g))
            vv = sum(max(x.get("vol_fol") or 0, 0) for x in s)
            if vv:
                sims.append(sum(x["pnl_fol"] for x in s) / vv)
        sims.sort()
        print(f"| {name} | {len(g)} | ${s0:,.0f} | ${s1:,.0f} | ${med:,.0f} | {up} of {len(g)} ({100 * up / len(g):.0f}%) | "
              f"{100 * s1 / v:+.2f}% | {100 * sims[100]:+.2f}% to {100 * sims[1899]:+.2f}% |")


if __name__ == "__main__":
    main()
