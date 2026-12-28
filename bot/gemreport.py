"""What the three-venue recorder (bot/crossgem.py) found: depth, feed delays, how far apart the venues price, the
5-point gaps between each pair and what following the leader on the other venue would have been worth, arbitrage
after fees, and how often Gemini settled differently from Kalshi. `build()` returns the numbers, `text()` the report.
Reads data/crypto_gem/; reads settled results from Kalshi and Gemini (public, cached in results.json)."""
import glob
import gzip
import json
import os
import statistics as st
import time
import urllib.parse

from . import crossgem as G
from .net import get_json

KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
HISTORY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "research", "crypto", "gem_settle.json")


def _lines(path):
    op = gzip.open if path.endswith(".gz") else open
    try:
        with op(path, "rt") as f:
            for line in f:
                try:
                    yield json.loads(line)
                except ValueError:
                    pass
    except OSError:
        return


def snapshots(sample=1):
    for i, s in enumerate(x for p in sorted(glob.glob(os.path.join(G.DIR, "snapshots_*.jsonl*"))) for x in _lines(p)):
        if i % sample == 0:
            yield s


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 4) if xs else None


def share(xs, f):
    xs = list(xs)
    return round(sum(1 for x in xs if f(x)) / len(xs), 4) if xs else None


def results(windows, now=None):
    """tk -> {k: 'yes'|'no', g: 'yes'|'no', k_strike, g_strike, k_final, g_final} for windows closed 2+ min ago."""
    now = time.time() if now is None else now
    try:
        with open(G.RESULTS) as f:
            got = json.load(f)
    except (OSError, ValueError):
        got = {}
    todo = [tk for tk, w in windows.items() if w["close"] < now - 120 and (tk not in got or None in (got[tk].get("k"), got[tk].get("g")))]
    for i in range(0, len(todo), 20):
        try:
            q = urllib.parse.quote(",".join(todo[i:i + 20]))
            for m in get_json(f"{KALSHI}/markets?tickers={q}&limit=100").get("markets", []):
                r = got.setdefault(m["ticker"], {})
                if m.get("result") in ("yes", "no"):
                    r.update(k=m["result"], k_strike=m.get("floor_strike"),
                             k_final=float(m["expiration_value"]) if m.get("expiration_value") else None)
        except Exception:
            pass
        time.sleep(0.4)
    for tk in todo:
        w = windows[tk]
        if not w.get("gsym"):
            continue
        ev = w["gsym"].split("-")[1]
        try:
            e = get_json(f"{G.GEM_API}/v1/prediction-markets/events/{ev}", tries=2)
            c = (e.get("contracts") or [{}])[0]
            if c.get("resolutionSide") in ("yes", "no"):
                got.setdefault(tk, {}).update(g=c["resolutionSide"], g_strike=float((c.get("strike") or {}).get("value") or 0) or None,
                                              g_final=float(c["settlementValue"]) if c.get("settlementValue") else None)
        except Exception:
            pass
        time.sleep(0.2)
    os.makedirs(G.DIR, exist_ok=True)
    G._save_json(G.RESULTS, got)
    return got


def build(sample=1):
    L = G.cfg()
    by_coin, mids, near, arb_snap, lags = {}, {p: [] for p in G.PAIRS}, {}, {}, {"p": [], "g": []}
    cover, t_first, t_last = {}, None, None
    for s in snapshots(sample):
        t_first = t_first or s["t"]
        t_last = s["t"]
        if s["cur"] != "kpg":
            continue
        c = s["coin"]
        cover[c] = cover.get(c, 0) + sample
        d = by_coin.setdefault(c, {v: {"up_sz": [], "down_sz": [], "spread": []} for v in G.VENUES})
        q = {v: G.quote(s[v]) for v in G.VENUES}
        for v in G.VENUES:
            d[v]["up_sz"].append(q[v]["ask_sz"])
            d[v]["down_sz"].append(q[v]["bid_sz"])
            d[v]["spread"].append(q[v]["spread"])
        if s.get("p_lag") is not None:
            lags["p"].append(s["p_lag"])
        if s.get("g_lag") is not None:
            lags["g"].append(s["g_lag"])
        if 60 <= s["left"] <= 840 and all(q[v]["spread"] is not None and q[v]["spread"] <= L["max_spread"] for v in G.VENUES):
            for a, b in G.PAIRS:
                mids[(a, b)].append(abs(q[a]["mid"] - q[b]["mid"]))
        for a in G.VENUES:
            for b in G.VENUES:
                if a != b:
                    r = G.arb(s[a], a, s[b], b)
                    if r:
                        arb_snap.setdefault(a + b, []).append(r[0])
    hours = {c: round(n / 3600, 2) for c, n in cover.items()}
    total_h = sum(hours.values())

    depth = {c: {v: {"up_sz": med(x["up_sz"]), "down_sz": med(x["down_sz"]), "spread": med(x["spread"])}
                 for v, x in d.items()} for c, d in by_coin.items()}
    apart = {a + b: {"n": len(xs), "median": med(xs), "2+": share(xs, lambda x: x >= 0.02 - 1e-9),
                     "5+": share(xs, lambda x: x >= 0.05 - 1e-9)} for (a, b), xs in mids.items()}
    arb_time = {k: {"n": len(xs), "median_edge": med(xs), "positive": share(xs, lambda x: x > 0)} for k, xs in arb_snap.items()}

    # 5-point gaps and following the leader on the other venue
    gaps = list(_lines(G.GAPS))
    gap_stats, follow = {}, {}
    for a, b in G.PAIRS:
        gs = [g for g in gaps if g["pair"] == a + b and g.get("dur") is not None]
        closed = [g for g in gs if g.get("closed_by")]
        gap_stats[a + b] = {"n": len(gs), "per_hour": round(len(gs) / total_h, 1) if total_h else None,
                            "median_s": med(g["dur"] for g in gs), "0.25s+": share(gs, lambda g: g["dur"] >= 0.25),
                            "1s+": share(gs, lambda g: g["dur"] >= 1.0),
                            "closed_by": {v: share(closed, lambda g, v=v: g["closed_by"] == v) for v in (a, b)}}
        for lead, fol in ((a, b), (b, a)):
            rows = {}
            for g in [g for g in gaps if g["pair"] == a + b]:
                c0, c5 = g["caps"].get("0") or {}, g["caps"].get("5") or {}
                if not c0.get(lead) or not c0.get(fol) or c0[lead].get("mid") is None or c0[fol].get("mid") is None:
                    continue                    # a venue with one side of its book empty has no mid
                side = "up" if c0[lead]["mid"] > c0[fol]["mid"] else "down"
                later = [x["mid"] for x in c5.values() if isinstance(x, dict) and x.get("mid") is not None]
                fair5 = st.mean(later) if later else None
                if fair5 is not None and side == "down":
                    fair5 = 1 - fair5
                lead0 = c0[lead]["mid"] if side == "up" else 1 - c0[lead]["mid"]
                for dl in ("0", "0.1", "0.25", "0.5", "1"):
                    cap = (g["caps"].get(dl) or {}).get(fol)
                    if not cap or cap.get(side) is None:
                        continue
                    px = cap[side]
                    cost = px + G.fee(fol, px)
                    r = rows.setdefault(dl, {"n": 0, "cost": 0.0, "at_lead": 0.0, "at_5s": 0.0, "n5": 0, "cost5": 0.0, "sz": []})
                    r["n"] += 1
                    r["cost"] += cost
                    r["at_lead"] += lead0 - cost
                    r["sz"].append(cap[side + "_sz"])
                    if fair5 is not None:
                        r["n5"] += 1
                        r["cost5"] += cost
                        r["at_5s"] += fair5 - cost
            follow[f"{fol} after {lead}"] = {dl: {"n": r["n"], "worth_at_leader": round(r["at_lead"] / r["cost"], 4) if r["cost"] else None,
                                                   "worth_5s_later": round(r["at_5s"] / r["cost5"], 4) if r["cost5"] else None,
                                                   "median_shares": med(r["sz"])} for dl, r in rows.items()}

    # arbitrage stretches
    arbs = list(_lines(G.ARBS))
    arb_stats = {}
    for a in G.VENUES:
        for b in G.VENUES:
            if a == b:
                continue
            xs = [x for x in arbs if x["up_on"] == a and x["down_on"] == b]
            arb_stats[a + b] = {"n": len(xs), "per_hour": round(len(xs) / total_h, 1) if total_h else None,
                                "median_s": med(x["dur"] for x in xs), "0.25s+": share(xs, lambda x: x["dur"] >= 0.25),
                                "1s+": share(xs, lambda x: x["dur"] >= 1.0),
                                "median_edge": med(x["edge0"] for x in xs), "max_edge": max((x["max_edge"] for x in xs), default=None),
                                "median_top_shares": med(x["top_sz0"] for x in xs),
                                "dollars_all": round(sum(x["dollars0"] for x in xs), 2),
                                "dollars_0.25s+": round(sum(x["dollars0"] for x in xs if x["dur"] >= 0.25), 2),
                                "dollars_1s+": round(sum(x["dollars0"] for x in xs if x["dur"] >= 1.0), 2)}

    # settlement: Gemini against Kalshi
    windows = G.load_windows()
    res = results(windows)
    both = {tk: r for tk, r in res.items() if r.get("k") and r.get("g")}
    diffs = [tk for tk, r in both.items() if r["k"] != r["g"]]
    sdiff = {}
    for tk, r in both.items():
        c = windows.get(tk, {}).get("coin")
        if c and r.get("k_strike") and r.get("g_strike"):
            sdiff.setdefault(c, []).append(abs(r["k_strike"] - r["g_strike"]) / r["k_strike"])
    return {"hours": hours, "since": t_first, "until": t_last, "depth": depth, "lags": {v: med(x) for v, x in lags.items()},
            "apart": apart, "arb_time": arb_time, "gaps": gap_stats, "follow": follow, "arbs": arb_stats,
            "settle": {"windows": len(both), "differ": len(diffs), "differ_list": diffs[:20],
                       "strike_gap_bp": {c: round(10000 * med(x), 2) for c, x in sdiff.items()}}}


def history(path=None):
    """Past windows on both Kalshi and Gemini (research/crypto/gem_settle.py): per coin, how many settled differently,
    how far apart the two strikes were, and the volume each venue reports (Kalshi: contracts; Gemini: its `volume`
    field, units not stated). None until the script has run."""
    try:
        with open(path or HISTORY) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    rows = [r for r in data.values() if r.get("k") and r.get("g")]
    if not rows:
        return None

    def block(rs):
        diff = [r for r in rs if r["k"] != r["g"]]
        sk = [abs(r["k_strike"] - r["g_strike"]) for r in rs if r.get("k_strike") and r.get("g_strike")]
        bp = [abs(r["k_strike"] - r["g_strike"]) / r["k_strike"] * 1e4 for r in rs if r.get("k_strike") and r.get("g_strike")]
        hi = [r for r in rs if r.get("k_strike") and r.get("g_strike")]
        return {"windows": len(rs), "differ": len(diff), "rate": round(len(diff) / len(rs), 4) if rs else None,
                "strike_usd": med(sk), "strike_bp": med(bp),
                "g_strike_higher": share(hi, lambda r: r["g_strike"] > r["k_strike"]),
                "k_volume": med(r.get("k_volume") for r in rs), "g_volume": med(r.get("g_volume") or 0 for r in rs),
                "g_traded": share(rs, lambda r: (r.get("g_volume") or 0) > 0)}

    coins = sorted({r["coin"] for r in rows}, key=["btc", "eth", "sol", "xrp"].index)
    return {"since": min(r["close"] for r in rows) - 900, "until": max(r["close"] for r in rows),
            "all": block(rows), "by_coin": {c: block([r for r in rows if r["coin"] == c]) for c in coins},
            "differ_list": [dict(r, tk=tk) for tk, r in sorted(data.items(), key=lambda x: x[1].get("close", 0))
                            if r.get("k") and r.get("g") and r["k"] != r["g"]][-30:]}


def text(b):
    n = G.NAMES
    pct = lambda x: "  -  " if x is None else f"{100 * x:5.1f}%"
    out = []
    if not b["since"]:
        return "no readings yet"
    out.append(f"three venues, {time.strftime('%m-%d %H:%M', time.localtime(b['since']))} to "
               f"{time.strftime('%H:%M', time.localtime(b['until']))}; hours with all three books current: "
               + ", ".join(f"{c.upper()} {h}" for c, h in b["hours"].items()))
    out.append(f"feed delay (arrival minus the venue's own time stamp), median: Polymarket {b['lags']['p']} s, Gemini {b['lags']['g']} s")
    out.append("\nshares at the best price, median (Up offer / Down offer) and spread:")
    for c, d in b["depth"].items():
        out.append(f"  {c.upper()}: " + "; ".join(f"{n[v]} {x['up_sz']:.0f} / {x['down_sz']:.0f}, {100 * (x['spread'] or 0):.0f}c"
                                                  for v, x in d.items() if x["up_sz"] is not None))
    out.append("\nhow far apart the mids are (1-14 min left, spreads <= 3c): median, share 2+ / 5+ pts apart")
    for k, x in b["apart"].items():
        if x["n"]:
            out.append(f"  {n[k[0]]}-{n[k[1]]}: {100 * x['median']:.1f} pts, {pct(x['2+'])} / {pct(x['5+'])} of {x['n']} readings")
    out.append("\n5-point gaps (the fast recorder's rule) by pair: count, per hour, median length, lasting 0.25 s+ / 1 s+, closed by")
    for k, x in b["gaps"].items():
        if x["n"]:
            cb = ", ".join(f"{n[v]} {pct(s)}" for v, s in x["closed_by"].items())
            out.append(f"  {n[k[0]]}-{n[k[1]]}: {x['n']}, {x['per_hour']}/h, {x['median_s']} s, {pct(x['0.25s+'])} / {pct(x['1s+'])}; moved to close it: {cb}")
    out.append("\nfollowing the leader: buy on one venue the side the other favours at a gap, taker fee, valued at the leader's"
               " mid then / at the three venues' average 5 s later (return per dollar), by delay")
    for k, rows in b["follow"].items():
        if rows:
            fol, lead = k.split(" after ")
            cells = "  ".join(f"{dl}s {pct(r['worth_at_leader'])}/{pct(r['worth_5s_later'])} (n {r['n']}, {r['median_shares'] or 0:.0f} sh)"
                              for dl, r in rows.items())
            out.append(f"  buy on {n[fol]} after {n[lead]}: {cells}")
    out.append("\narbitrage (Up on one venue + Down on another under $1 a pair after both taker fees): count, per hour, median "
               "length, lasting 0.25 s+ / 1 s+, median / best edge per pair, median shares at the top, dollars at the start "
               "(top 3 levels): all / lasting 0.25 s+ / 1 s+")
    for k, x in b["arbs"].items():
        if x["n"]:
            out.append(f"  Up on {n[k[0]]}, Down on {n[k[1]]}: {x['n']}, {x['per_hour']}/h, {x['median_s']} s, {pct(x['0.25s+'])} / "
                       f"{pct(x['1s+'])}, {100 * x['median_edge']:.2f}c / {100 * x['max_edge']:.2f}c, {x['median_top_shares']:.0f} sh, "
                       f"${x['dollars_all']:.2f} / ${x['dollars_0.25s+']:.2f} / ${x['dollars_1s+']:.2f}")
    out.append("  in the once-a-second readings, the cheapest pair's edge: " + "; ".join(
        f"{n[k[0]]}+{n[k[1]]} median {100 * x['median_edge']:.1f}c, positive {pct(x['positive'])}" for k, x in b["arb_time"].items() if x["n"]))
    s = b["settle"]
    out.append(f"\nsettlement: {s['windows']} windows settled on both Kalshi and Gemini, {s['differ']} settled differently; "
               "strikes apart, median (basis points): " + ", ".join(f"{c.upper()} {x}" for c, x in s["strike_gap_bp"].items()))
    if s["differ_list"]:
        out.append("  differed: " + ", ".join(s["differ_list"]))
    return "\n".join(out)
