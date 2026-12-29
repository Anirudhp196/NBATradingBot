"""Step 6: tables for picks/RESULTS.md from data/picks/copies_{PERIOD}.json (+ us.json, ranks, leaders, signals).

Return = P&L / money put in ($10 stake + our buy fee). Copies carry sampling weights so totals stand for every signal.
90% ranges: 2,000 resamples of whole (period, wallet) units, and separately of whole events (a game or question).
"won vs priced": copies held to settlement, wins against the sum of our buy prices (what the price said to expect).

Usage: python3 research/sweep/copy_traders/picks/analyze_picks.py        (writes picks/tables.md)
"""
import collections
import random

from cfgp import DELAYS, PERIODS, US_FEE, hpath, load, rpath

GROUPS = (("monthly10", "Monthly top 10"), ("monthly20", "Monthly top 20"),
          ("alltime10", "All-time top 10"), ("alltime20", "All-time top 20"))
FILTERS = (("all", "copy everything"), ("a", "a conviction"), ("b", "b consensus"), ("c", "c specialist"),
           ("d", "d price 20-85c"), ("e", "e directional only"), ("f", "f US-listed (US fee)"),
           ("g", "g = c+d+e"), ("gf", "g + f (US fee)"))
DL = [("d0", "leader's price")] + [(f"d{d}", f"{d // 60} min" if d >= 60 else f"{d} s") for d in DELAYS]
DAYS = {p[0]: (p[2] - p[1]) / 86400 for p in PERIODS}


def members(L, label, g):
    k, n = g[:-2], int(g[-2:])
    return set(L[label][k][:n])


def us_val(r, d):
    """The same copy with Polymarket US's API taker fee instead of the international one."""
    x = r.get(d) or {}
    if x.get("pnl") is None or d == "d0":
        return x.get("pnl"), x.get("cost")
    b = x["buy"]
    sh = 10.0 / b
    cost = 10.0 + sh * US_FEE * b * (1 - b)
    if x.get("how") == "sold" and x.get("sell") is not None:
        val = sh * x["sell"] - sh * US_FEE * x["sell"] * (1 - x["sell"])
    else:
        val = x["value"]
    return val - cost, cost


def select(rows, L, label, g, f):
    ws = members(L, label, g)
    if f == "b":
        return [r for r in rows if r["kind"] == "consensus" and r.get("group") == g]
    rs = [r for r in rows if r["kind"] == "leader" and r["wallet"] in ws]
    keep = {"all": lambda r: True, "a": lambda r: r["f_conv"], "c": lambda r: r["f_spec"], "d": lambda r: r["f_band"],
            "e": lambda r: r["f_dir"], "f": lambda r: r.get("us_market") is True,
            "g": lambda r: r["f_spec"] and r["f_band"] and r["f_dir"],
            "gf": lambda r: r["f_spec"] and r["f_band"] and r["f_dir"] and r.get("us_market") is True}[f]
    return [r for r in rs if keep(r)]


def vals(rs, d, us):
    out = []
    for r in rs:
        p, c = us_val(r, d) if us else ((r.get(d) or {}).get("pnl"), (r.get(d) or {}).get("cost"))
        if p is not None:
            out.append((r, p, c))
    return out


def stats(v, reps=2000, seed=7):
    p = sum(r["weight"] * x for r, x, _ in v)
    c = sum(r["weight"] * y for r, _, y in v)
    n = sum(r["weight"] for r, _, _ in v)
    res = {"n": n, "priced": len(v), "pnl": p, "cost": c, "roi": p / c if c else None}
    for key in ("unit", "ev"):
        grp = collections.defaultdict(lambda: [0.0, 0.0])
        for r, x, y in v:
            g = grp[r[key]]
            g[0] += r["weight"] * x
            g[1] += r["weight"] * y
        ks = list(grp.values())
        if len(ks) >= 2 and reps:
            rnd = random.Random(seed)
            sims = []
            for _ in range(reps):
                s = rnd.choices(ks, k=len(ks))
                cc = sum(y for _, y in s)
                if cc:
                    sims.append(sum(x for x, _ in s) / cc)
            sims.sort()
            res[key] = (sims[int(0.05 * len(sims))], sims[int(0.95 * len(sims)) - 1])
        else:
            res[key] = None
    held = [(r, x, y) for r, x, y in v if r.get("final") is not None and (r.get(dkey(v)) or {}).get("how") == "settled"]
    res["won"] = sum(r["weight"] for r, _, _ in held if r["final"] >= 0.99)
    res["exp"] = sum(r["weight"] * (r[dkey(v)]["buy"]) for r, _, _ in held)
    res["held"] = sum(r["weight"] for r, _, _ in held)
    srt = sorted(v, key=lambda t: -t[1])
    k = max(1, len(srt) // 100)
    tot = sum(x for _, x, _ in srt)
    res["top1"] = sum(x for _, x, _ in srt[:k])
    res["raw_pnl"] = tot
    res["raw_cost"] = sum(y for _, _, y in srt)
    return res


_D = {"d": "d300"}


def dkey(v):
    return _D["d"]


def pct(x):
    return "  -  " if x is None else f"{100 * x:+.1f}%"


def rng(t):
    return "-" if not t else f"{100 * t[0]:+.0f}% to {100 * t[1]:+.0f}%"


def money(x):
    return f"{x:+,.0f}" if abs(x) >= 100 else f"{x:+,.2f}"


def main():
    L = load(hpath("leaders.json"))
    us = load(rpath("us.json"), {})
    data = {}
    for label, _, _ in PERIODS:
        rows = load(rpath(f"copies_{label}.json"))
        if not rows:
            continue
        for r in rows:
            u = us.get(r["cond"]) or {}
            r["us_market"] = u.get("market")
            r["unit"] = (label, r["wallet"])
            r["ev"] = (label, r.get("event") or r.get("slug") or r["cond"])
            r.setdefault("f_conv", False)
            r.setdefault("f_spec", False)
            r.setdefault("f_band", False)
            r.setdefault("f_dir", True)
        data[label] = rows
    labels = list(data)
    days = sum(DAYS[x] for x in labels)
    out = [f"Periods: {', '.join(labels)} ({days:.0f} follow days). Weighted copies; $10 each.\n"]
    for d, dn in DL:
        _D["d"] = d
        out.append(f"\n### All periods pooled, copies {dn} after the leader\n")
        out.append("| Group | Filter | Copies | Copies a month | Put in | P&L | Return | 90% range (wallets) | 90% range (events) | "
                   "Held to settlement: won vs priced | P&L of the best 1% of copies (raw $10 copies) | Periods positive |")
        out.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for g, gn in GROUPS:
            for f, fn in FILTERS:
                us_fee = f in ("f", "gf")
                v = []
                per = []
                for label in labels:
                    vv = vals(select(data[label], L, label, g, f), d, us_fee)
                    v += vv
                    s1 = stats(vv, reps=0) if vv else None
                    per.append(s1["roi"] if s1 and s1["cost"] else None)
                if not v:
                    out.append(f"| {gn} | {fn} | 0 | | | | | | | | | |")
                    continue
                s = stats(v)
                pos = sum(1 for x in per if x is not None and x > 0)
                have = sum(1 for x in per if x is not None)
                out.append(f"| {gn} | {fn} | {s['n']:,.0f} | {s['n'] / days * 30:,.0f} | ${s['cost']:,.0f} | ${money(s['pnl'])} | "
                           f"{pct(s['roi'])} | {rng(s['unit'])} | {rng(s['ev'])} | "
                           f"{s['won']:,.0f} of {s['held']:,.0f} vs {s['exp']:,.1f} | ${money(s['top1'])} of ${money(s['raw_pnl'])} "
                           f"({len(v)} priced) | {pos} of {have} |")
    _D["d"] = "d300"
    out.append("\n### By period, copies 5 min after the leader (return; weighted copies)\n")
    out.append("| Group | Filter | " + " | ".join(labels) + " |")
    out.append("|---|---|" + "---|" * len(labels))
    for g, gn in GROUPS:
        for f, fn in FILTERS:
            cells = []
            for label in labels:
                vv = vals(select(data[label], L, label, g, f), "d300", f in ("f", "gf"))
                if not vv:
                    cells.append("-")
                    continue
                s = stats(vv, reps=0)
                cells.append(f"{pct(s['roi'])} ({s['n']:,.0f})")
            out.append(f"| {gn} | {fn} | " + " | ".join(cells) + " |")
    # leaders' own PnL series in the follow window
    out.append("\n### Leaders' own PnL (their public PnL series), 30 days before T0 and over the follow window\n")
    out.append("| Period | Group | PnL before (30 d) | All-time PnL at T0 | Own PnL in the follow window | Up in the follow window |")
    out.append("|---|---|---|---|---|---|")
    for label in labels:
        rank = load(rpath(f"ranks_{label}.json"))
        for g, gn in GROUPS:
            ws = [rank[w] for w in members(L, label, g) if w in rank]
            out.append(f"| {label} | {gn} | ${sum(x.get('pnl_sel') or 0 for x in ws):,.0f} | ${sum(x.get('pnl_all') or 0 for x in ws):,.0f} | "
                       f"${sum(x.get('pnl_fol') or 0 for x in ws):,.0f} | {sum(1 for x in ws if (x.get('pnl_fol') or 0) > 0)} of {len(ws)} |")
    # how often each filter applies, and why copies were not made
    out.append("\n### Signals and how copies ended (5 min, all leaders, weighted)\n")
    for label in labels:
        sig = load(rpath(f"signals_{label}.json"), {})
        prof = load(rpath(f"profile_{label}.json"), {})
        rows = [r for r in data[label] if r["kind"] == "leader"]
        n = sum(r["weight"] for r in rows)
        end = collections.Counter()
        for r in rows:
            x = r.get("d300") or {}
            end[x.get("how") or x.get("skip") or "?"] += r["weight"]
        flags = {k: sum(r["weight"] for r in rows if r[k]) / n if n else 0 for k in ("f_conv", "f_spec", "f_band", "f_dir")}
        out.append(f"- {label}: {n:,.0f} leader signals ({sum(1 for r in rows)} priced) from {len(sig.get('wallets', {}))} wallets; "
                   f"share passing a {flags['f_conv']:.1%}, c {flags['f_spec']:.1%}, d {flags['f_band']:.1%}, e {flags['f_dir']:.2%}; "
                   f"market-maker-like wallets {sum(1 for p in prof.values() if p.get('mm_like'))} of {len(prof)}; "
                   f"truncated activity {sum(1 for m in sig.get('wallets', {}).values() if m.get('truncated'))}; "
                   "consensus signals " + ", ".join(f"{k} {v['signals']}" for k, v in sig.get("consensus", {}).items()) + "; "
                   f"ends: " + ", ".join(f"{k} {v:,.0f}" for k, v in end.most_common()))
    text = "\n".join(out)
    print(text)
    with open(hpath("tables.md"), "w") as f:
        f.write(text + "\n")


if __name__ == "__main__":
    main()
