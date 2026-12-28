"""Step 3: choose the wallets to follow, from ranks.json (information before T0 only).

- pnl:     top 20 by position PnL (realized + marked) over the 30 days before T0; 10+ fills in that window.
- volume:  top 20 by traded USDC over the same 30 days.
- winrate: top 20 by share of positions closed in profit in that window; 30+ closed positions and PnL > 0.
- random1, random2: 20 each, drawn at random from active pool wallets (10+ fills and $1,000+ traded in the window),
  as the baseline "copy anyone" group.
Output leaders.json.
"""
import random

from cfg import load, save

N = 20


def main():
    r = load("ranks.json")
    rows = [x for x in r.values() if x.get("n_sel") is not None]
    act = [x for x in rows if (x.get("n_sel") or 0) >= 10 and (x.get("vol_sel") or 0) >= 1000]
    pnl = sorted([x for x in act if x.get("pnl_sel") is not None], key=lambda x: -x["pnl_sel"])[:N]
    vol = sorted(act, key=lambda x: -x["vol_sel"])[:N]
    wr = sorted([x for x in act if (x.get("closed") or 0) >= 30 and (x.get("pnl_sel") or 0) > 0],
                key=lambda x: (-x["win_rate"], -x["closed"]))[:N]
    rnd = random.Random(2026)
    pick = rnd.sample(act, 2 * N)
    groups = {"pnl": [x["wallet"] for x in pnl], "volume": [x["wallet"] for x in vol],
              "winrate": [x["wallet"] for x in wr],
              "random1": [x["wallet"] for x in pick[:N]], "random2": [x["wallet"] for x in pick[N:]]}
    save("leaders.json", {"groups": groups, "n_active": len(act), "n_ranked": len(rows)})
    for g, ws in groups.items():
        print(g)
        for w in ws:
            x = r[w]
            print(f"  {w}  sel pnl {x.get('pnl_sel') or 0:>12,.0f}  vol {x.get('vol_sel') or 0:>14,.0f}  fills {x.get('n_sel') or 0:>7}"
                  f"  win {x.get('win_rate') if x.get('win_rate') is None else round(x['win_rate'], 3)} ({x.get('closed')})"
                  f"  | follow pnl {x.get('pnl_fol') or 0:>12,.0f}")


if __name__ == "__main__":
    main()
