"""Step 6: tables for RESULTS.md from copies.json (+ us.json, ranks.json, leaders.json, follow_meta.json).

Return = P&L / money put in (the $10 stake plus our buy fee). Sampled wallets (more than 150 copies) carry a weight so
totals stand for all their copies. 90% ranges: 2,000 resamples of whole wallets, and separately of whole events
(a game or question), because copies of one wallet, and copies in one event, rise and fall together.
"""
import collections
import random
import sys

from cfg import load
import usmatch

GROUPS = (("pnl", "Top 20 by 30-day PnL"), ("volume", "Top 20 by 30-day volume"),
          ("winrate", "Top 20 by win rate"), ("random", "40 random active accounts"))
DELAYS = (("d0", "leader's own price, no fee"), ("d30", "30 s later"), ("d300", "5 min later"))


def groups_of(leaders):
    g = {k: set(v) for k, v in leaders["groups"].items()}
    g["random"] = g.pop("random1", set()) | g.pop("random2", set())
    return g


def roi(rows, d):
    c = sum(r["weight"] * r[d]["cost"] for r in rows if r.get(d) and r[d].get("pnl") is not None)
    p = sum(r["weight"] * r[d]["pnl"] for r in rows if r.get(d) and r[d].get("pnl") is not None)
    return p, c


def boot(rows, d, key, reps=2000, seed=5):
    grp = collections.defaultdict(list)
    for r in rows:
        if r.get(d) and r[d].get("pnl") is not None:
            grp[r[key] or "?"].append(r)
    ks = list(grp)
    if len(ks) < 2:
        return None
    rnd = random.Random(seed)
    sims = []
    for _ in range(reps):
        p = c = 0.0
        for k in rnd.choices(ks, k=len(ks)):
            for r in grp[k]:
                p += r["weight"] * r[d]["pnl"]
                c += r["weight"] * r[d]["cost"]
        if c:
            sims.append(p / c)
    sims.sort()
    return sims[int(0.05 * len(sims))], sims[int(0.95 * len(sims)) - 1]


def prep(rows):
    for r in rows:
        r["ev"] = r.get("event") or r.get("slug") or r.get("cond")
        if r.get("d0"):
            r["d0"]["cost"] = 10.0
    return rows


def pct(x):
    return "  -   " if x is None else f"{100 * x:+.1f}%"


def share(x):
    return "  -  " if x is None else f"{100 * x:.0f}%"


def money(x):
    return f"{x:+,.0f}" if abs(x) >= 100 else f"{x:+,.2f}"


def main_table(rows, gs, out):
    out.append("| Group | Delay | Signals | Copies made | Put in | P&L | Return | 90% range (wallets) | 90% range (events) |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    for g, name in GROUPS:
        rs = [r for r in rows if r["wallet"] in gs[g]]
        sig = sum(r["weight"] for r in rs)
        for d, dn in DELAYS:
            ok = [r for r in rs if r.get(d) and r[d].get("pnl") is not None]
            p, c = roi(ok, d)
            n = sum(r["weight"] for r in ok)
            a, b = boot(ok, d, "wallet") or (None, None)
            e1, e2 = boot(ok, d, "ev") or (None, None)
            out.append(f"| {name} | {dn} | {sig:,.0f} | {n:,.0f} | ${c:,.0f} | ${money(p)} | {pct(p / c if c else None)} | "
                       f"{pct(a)} to {pct(b)} | {pct(e1)} to {pct(e2)} |")


def concentration(rows, gs, out, d="d30"):
    """On the copies actually priced (no sampling weights), so 'best 5' means five real copies."""
    out.append("| Group | Copies priced | P&L | Best 5 copies | Best 1% of copies | P&L without best 1% | Best wallet's P&L | Return without best wallet |")
    out.append("|---|---|---|---|---|---|---|---|")
    for g, name in GROUPS:
        rs = [r for r in rows if r["wallet"] in gs[g] and r.get(d) and r[d].get("pnl") is not None]
        if not rs:
            continue
        p = sum(r[d]["pnl"] for r in rs)
        srt = sorted(rs, key=lambda r: -r[d]["pnl"])
        t5 = sum(r[d]["pnl"] for r in srt[:5])
        k = max(1, len(rs) // 100)
        t1 = sum(r[d]["pnl"] for r in srt[:k])
        byw = collections.defaultdict(float)
        for r in rs:
            byw[r["wallet"]] += r["weight"] * r[d]["pnl"]
        bw = max(byw, key=lambda w: byw[w])
        p2, c2 = roi([r for r in rs if r["wallet"] != bw], d)
        out.append(f"| {name} | {len(rs):,} | ${money(p)} | ${money(t5)} | ${money(t1)} ({k}) | ${money(p - t1)} | "
                   f"${money(byw[bw])} (weighted) | {pct(p2 / c2 if c2 else None)} |")


def wallet_spread(rows, gs, out):
    """Each wallet counted once, whatever its number of copies."""
    out.append("| Group | Wallets with 10+ copies priced | Copy return > 0 at leader's price | at 30 s | at 5 min | Median wallet, leader's price | Median wallet, 30 s | Median wallet, 5 min |")
    out.append("|---|---|---|---|---|---|---|---|")
    for g, name in GROUPS:
        res = {d: [] for d, _ in DELAYS}
        n = 0
        for w in gs[g]:
            rs = [r for r in rows if r["wallet"] == w]
            if sum(1 for r in rs if (r.get("d30") or {}).get("pnl") is not None) < 10:
                continue
            n += 1
            for d, _ in DELAYS:
                p, c = roi(rs, d)
                if c:
                    res[d].append(p / c)
        med = lambda xs: sorted(xs)[len(xs) // 2] if xs else None
        up = lambda xs: f"{sum(1 for x in xs if x > 0)} of {len(xs)}"
        out.append(f"| {name} | {n} | {up(res['d0'])} | {up(res['d30'])} | {up(res['d300'])} | {pct(med(res['d0']))} | "
                   f"{pct(med(res['d30']))} | {pct(med(res['d300']))} |")


def leaders_own(rank, gs, out):
    out.append("| Group | Wallets | Their own PnL, 30 days before T0 | Their own PnL, T0 to T1 (5 weeks) | Wallets up in T0-T1 | T0 to 2026-12-25 |")
    out.append("|---|---|---|---|---|---|")
    for g, name in GROUPS:
        ws = [rank[w] for w in gs[g] if w in rank]
        s0 = sum(x.get("pnl_sel") or 0 for x in ws)
        s1 = sum(x.get("pnl_fol") or 0 for x in ws)
        s2 = sum(x.get("pnl_fol_now") or 0 for x in ws)
        up = sum(1 for x in ws if (x.get("pnl_fol") or 0) > 0)
        out.append(f"| {name} | {len(ws)} | ${s0:,.0f} | ${s1:,.0f} | {up} of {len(ws)} | ${s2:,.0f} |")


def per_wallet(rows, rank, meta, gs, g, out, d="d30"):
    out.append("| Wallet | Groups | Copies (all) | Fills T0-T1 | PnL before T0 (30 d) | Own PnL T0-T1 | Copy return, leader's price | Copy return, 30 s | Copy P&L, 30 s |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    for w in sorted(gs[g], key=lambda w: -((rank.get(w) or {}).get("pnl_sel") or 0)):
        rs = [r for r in rows if r["wallet"] == w]
        p0, c0 = roi(rs, "d0")
        p, c = roi(rs, d)
        m = meta["wallets"].get(w, {})
        x = rank.get(w, {})
        out.append(f"| `{w[:10]}…` | {','.join(m.get('groups', []))} | {m.get('episodes', 0)}{' (trunc.)' if m.get('truncated_at') else ''} | "
                   f"{x.get('n_fol') or 0:,.0f} | ${x.get('pnl_sel') or 0:,.0f} | ${x.get('pnl_fol') or 0:,.0f} | "
                   f"{pct(p0 / c0 if c0 else None)} | {pct(p / c if c else None)} | ${money(p)} |")


def split(rows, gs, out, keyf, title, d="d30", groups=("pnl", "volume", "winrate", "random")):
    out.append(f"| {title} | " + " | ".join(f"{dict(GROUPS)[g]}: copies, return" for g in groups) + " |")
    out.append("|---|" + "---|" * len(groups))
    keys = collections.Counter(keyf(r) for r in rows)
    for k, _ in keys.most_common():
        if k == "no fill":
            continue
        cells = []
        for g in groups:
            rs = [r for r in rows if r["wallet"] in gs[g] and keyf(r) == k and r.get(d) and r[d].get("pnl") is not None]
            p, c = roi(rs, d)
            cells.append(f"{sum(r['weight'] for r in rs):,.0f}, {pct(p / c if c else None)}")
        out.append(f"| {k} | " + " | ".join(cells) + " |")


LEAGUE = {"nba": "NBA", "nfl": "NFL", "nhl": "NHL", "cfb": "college football", "cbb": "college basketball",
          "mlb": "MLB", "atp": "tennis", "wta": "tennis", "cs2": "esports", "lol": "esports", "dota2": "esports",
          "val": "esports"}


def category(r):
    info = r.get("info") or {}
    s = (info.get("event_slug") or r.get("event") or r.get("slug") or "").lower()
    if "updown" in s or "up-or-down" in s:
        return "crypto up/down"
    if info.get("sports_type") or usmatch.SPORT.match(s):
        lg = s.split("-")[0]
        return "sports: " + LEAGUE.get(lg, "soccer and other")
    if any(k in s for k in ("bitcoin", "btc", "ethereum", "solana", "xrp", "crypto")):
        return "crypto, other"
    return "other (politics, world, culture, finance)"


def band(r, d="d30"):
    x = (r.get(d) or {}).get("buy")
    if x is None:
        return "no fill"
    for lo, hi in ((0, .2), (.2, .45), (.45, .55), (.55, .8), (.8, .95), (.95, 1.01)):
        if lo <= x < hi:
            return f"{lo:.2f}-{min(hi, 1):.2f}"


US_FEE = 0.0695          # Polymarket US API taker rate (docs, read 2026-12-23; 70% rebated until 2026-12-31: not counted)


def us_pnl(r, d):
    x = r.get(d) or {}
    if x.get("pnl") is None:
        return None
    b = x["buy"]
    sh = 10.0 / b
    cost = 10.0 + sh * US_FEE * b * (1 - b)
    if x.get("how") == "sold" and x.get("sell") is not None:
        val = sh * x["sell"] - sh * US_FEE * x["sell"] * (1 - x["sell"])
    else:
        val = x["value"]
    return val - cost, cost


def us_table(rows, gs, out):
    out.append("| Group | Signals | Share on US (event) | Share on US (same market) | Share of leaders' $ on US (same market) | "
               "US-listed copies, 30 s: P&L, return (US fee) | 90% range (wallets) | 5 min: return (US fee) |")
    out.append("|---|---|---|---|---|---|---|---|")
    for g, name in GROUPS:
        rs = [r for r in rows if r["wallet"] in gs[g]]
        w = sum(r["weight"] for r in rs)
        ev = sum(r["weight"] for r in rs if r.get("us_event"))
        mk = sum(r["weight"] for r in rs if r.get("us_market"))
        usd = sum(r["weight"] * r["lusdc"] for r in rs)
        usd_m = sum(r["weight"] * r["lusdc"] for r in rs if r.get("us_market"))
        cells = []
        for d in ("d30", "d300"):
            sub = []
            for r in rs:
                if not r.get("us_market"):
                    continue
                x = us_pnl(r, d)
                if x:
                    rr = dict(r)
                    rr[d] = {"pnl": x[0], "cost": x[1]}
                    sub.append(rr)
            p, c = roi(sub, d)
            ci = boot(sub, d, "wallet") or (None, None)
            cells.append((sum(r["weight"] for r in sub), p, c, ci))
        n30, p30, c30, ci30 = cells[0]
        _, p5, c5, _ = cells[1]
        out.append(f"| {name} | {w:,.0f} | {share(ev / w if w else None)} | {share(mk / w if w else None)} | "
                   f"{share(usd_m / usd if usd else None)} | {n30:,.0f} copies, ${money(p30)}, {pct(p30 / c30 if c30 else None)} | "
                   f"{pct(ci30[0])} to {pct(ci30[1])} | {pct(p5 / c5 if c5 else None)} |")


def main():
    rows = prep(load("copies.json"))
    leaders = load("leaders.json")
    gs = groups_of(leaders)
    rank = load("ranks.json")
    meta = load("follow_meta.json")
    us = load("us.json", {})
    for r in rows:
        u = us.get(r["cond"]) or {}
        r["us_event"], r["us_market"] = u.get("event"), u.get("market")
    out = []
    out.append("### Copier result by group and delay\n")
    main_table(rows, gs, out)
    out.append("\n### Wallet by wallet (each wallet counted once)\n")
    wallet_spread(rows, gs, out)
    out.append("\n### Leaders' own PnL (their public PnL series, same weeks)\n")
    leaders_own(rank, gs, out)
    out.append("\n### How much comes from a few copies (30 s delay)\n")
    concentration(rows, gs, out)
    out.append("\n### By market type (30 s delay)\n")
    split(rows, gs, out, category, "Type")
    out.append("\n### By our entry price (30 s delay)\n")
    split(rows, gs, out, band, "Price")
    out.append("\n### How copies ended (30 s delay; copies not made counted by signal)\n")
    end = lambda r: (r.get("d30") or {}).get("how") or (r.get("d30") or {}).get("skip") or "?"
    out.append("| End | " + " | ".join(dict(GROUPS)[g] for g, _ in GROUPS) + " |")
    out.append("|---|" + "---|" * len(GROUPS))
    for k, _ in collections.Counter(end(r) for r in rows).most_common():
        out.append(f"| {k} | " + " | ".join(f"{sum(r['weight'] for r in rows if r['wallet'] in gs[g] and end(r) == k):,.0f}"
                                            for g, _ in GROUPS) + " |")
    out.append("\n### Polymarket US: share of the leaders' trades listed there, and the copies in those markets\n")
    us_table(rows, gs, out)
    out.append("\n### Listed on Polymarket US? (30 s delay, international prices and fee)\n")
    split(rows, gs, out, lambda r: {True: "market matched on US", False: "not on US"}.get(r.get("us_market"),
          "event on US, market not matched" if r.get("us_event") else ("not on US" if r.get("us_event") is False else "unknown")),
          "Polymarket US")
    for g, name in GROUPS:
        out.append(f"\n### Per wallet: {name}\n")
        per_wallet(rows, rank, meta, gs, g, out)
    text = "\n".join(out)
    print(text)
    with open(__file__.replace("analyze.py", "tables.md"), "w") as f:
        f.write(text + "\n")


if __name__ == "__main__":
    main()
