"""Late-window variant of the crypto paper test, tracked on the side (owner's request 2026-12-24; not in the UI).

The live test (bot/crossfollow.py) buys at the first qualifying reading of each window, which is usually a minute
or two in. This asks what the same rule earns when it waits for the window's last minutes (config.CROSS_LATE):
the first reading inside each stretch that passes the live rule (5+ pt gap, both spreads <= 3c, 25+ shares at
the best price, side Kalshi favours), $10 walked through that reading's Polymarket book, priced again 5, 10, 30
and 60 s later, app and API fees, settled from Kalshi's result.

Nothing new is recorded: the recorder saves both books at every 5 s reading, so replaying them with the live
code (signal, open_trade, add_fills, score) gives what a live late track would have logged, back to the first
snapshot. Each run rebuilds the trades; Kalshi's results are cached in data/crypto/late.json, the report is
also written to data/crypto/late.txt. `python3 run.py crypto late`.
"""
import glob, gzip, json, os, random, time

from . import config as C, crossfollow as X

PATH = os.path.join(X.DIR, "late.json")
REPORT = os.path.join(X.DIR, "late.txt")


def snapshots(pattern=None):
    """tk -> readings sorted by time, from every snapshot file (gzipped days too)."""
    seen, out = set(), {}
    for path in sorted(glob.glob(pattern or os.path.join(X.DIR, "snapshots_*.jsonl*"))):
        op = gzip.open if path.endswith(".gz") else open
        with op(path, "rt") as f:
            for line in f:
                try:
                    s = json.loads(line)
                except ValueError:
                    continue                                # the line being written as we read
                key = (s["tk"], round(s["t"]))               # 12:55-13:24 ET 2026-12-24 two recorders wrote each reading
                if key not in seen:
                    seen.add(key)
                    out.setdefault(s["tk"], []).append(s)
    for v in out.values():
        v.sort(key=lambda s: s["t"])
    return out


def trades(by_tk, stretches=None):
    """First qualifying reading per window, coin and stretch, filled at each delay from the readings after it."""
    rows = []
    for tk, snaps in sorted(by_tk.items()):
        for name, (lo, hi) in (stretches or C.CROSS_LATE["stretches"]).items():
            cfg = dict(C.CROSS, min_left_s=lo, max_left_s=hi)
            for i, s in enumerate(snaps):
                side = X.signal(s, cfg)
                if not side:
                    continue
                r = X.open_trade(dict(s, slug=None), side, cfg)
                r["id"], r["stretch"] = f"{tk}:{name}", name
                for s2 in snaps[i:]:
                    X.add_fills(r, s2, cfg)
                    if len(r["fills"]) == len(cfg["delays_s"]):
                        break
                rows.append(r)
                break
    return rows


def _load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def run(now=None, fetch=None, pattern=None, path=PATH):
    """Rebuild the late trades, settle closed windows (results cached in `path`), save, return the rows."""
    now = now or time.time()
    cache = _load(path).get("results", {})
    rows = trades(snapshots(pattern))
    closed = lambda r: r["close"] < now - 120
    due = sorted({r["tk"] for r in rows if closed(r) and cache.get(r["tk"]) not in ("yes", "no")})
    if due:
        try:
            cache.update({k: v for k, v in (fetch or X._kalshi_results)(due).items() if v in ("yes", "no")})
        except Exception:
            pass                                             # Kalshi unreachable: those stay open until the next run
    for r in rows:
        if closed(r) and cache.get(r["tk"]) in ("yes", "no"):
            X.score(r, cache[r["tk"]] == "yes")
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"updated": now, "results": cache, "rows": rows}, f)
    os.replace(tmp, path)
    return rows


# ---------- report ----------
def _kp(r):
    return r["k_mid"] if r["side"] == "up" else 1 - r["k_mid"]


def _pp(r):
    return r["pm_mid"] if r["side"] == "up" else 1 - r["pm_mid"]


def _range(rs, n=2000):
    """90% range of the return at the signal, resampling whole close times (coins in one window move together)."""
    groups = {}
    for r in rs:
        groups.setdefault(r["close"], []).append(r)
    g, rnd, vals = list(groups.values()), random.Random(1), []
    if len(g) < 3:
        return None
    for _ in range(n):
        pick = [r for _ in g for r in rnd.choice(g)]
        c = sum(r["pnl"]["0"]["app_cost"] for r in pick)
        vals.append(sum(r["pnl"]["0"]["app"] for r in pick) / c)
    vals.sort()
    return vals[int(0.05 * n)], vals[int(0.95 * n)]


def _line(name, rs):
    done = [r for r in rs if r["status"] in ("won", "lost") and r["fills"].get("0")]
    if not done:
        return f"  {name:12} no settled trades yet ({len(rs)} open)"
    cost = sum(r["pnl"]["0"]["app_cost"] for r in done)
    pnl = sum(r["pnl"]["0"]["app"] for r in done)
    exp = sum(r["fills"]["0"]["shares"] * _kp(r) - r["pnl"]["0"]["app_cost"] for r in done)
    rg = _range(done)
    later = []
    for d in [str(d) for d in C.CROSS["delays_s"] if d]:
        b = [r for r in done if r["fills"].get(d)]
        if b:
            later.append(f"+{d}s {sum(r['pnl'][d]['app'] for r in b) / sum(r['pnl'][d]['app_cost'] for r in b):+.0%} ({len(b)})")
    won = sum(r["status"] == "won" for r in done)
    return (f"  {name:12} {len(done):3} trades  won {won:3}-{len(done) - won:<3} (Kalshi's prices expected {sum(map(_kp, done)):5.1f}, "
            f"Polymarket's {sum(map(_pp, done)):5.1f})  avg price {100 * sum(r['fills']['0']['price'] for r in done) / len(done):4.1f}c  "
            f"profit ${pnl:+8.2f}  return {pnl / cost:+6.1%}" + (f" [{rg[0]:+.0%}, {rg[1]:+.0%}]" if rg else "") +
            f"  Kalshi-expected {exp / cost:+6.1%}  | " + "  ".join(later) +
            (f"  | {len(rs) - len(done)} open" if len(rs) > len(done) else ""))


def report(rows, main=None, now=None):
    """Text record: each late stretch by coin, and the live (early) trades next to it on the same windows."""
    main = [r for r in (main or []) if r["status"] in ("won", "lost") and r["fills"].get("0")]
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now or time.time()))
    out = [f"Crypto late-window track, as of {stamp} (paper, $10 a trade, app fee 0.11; return range is 90%, windows resampled)",
           "Same rule as the live test, but the first qualifying reading inside the stretch. Rebuilt from the 5 s snapshots.",
           "'forward only' = windows closing after " + time.strftime("%Y-%m-%d %H:%M", time.localtime(C.CROSS_LATE["forward_from"])) +
           "; earlier ones were backfilled from readings already seen when the stretch was chosen.", ""]
    for name in C.CROSS_LATE["stretches"]:
        rs = [r for r in rows if r["stretch"] == name]
        out.append(f"{name} ({C.CROSS_LATE['stretches'][name][1]}-{C.CROSS_LATE['stretches'][name][0]} s left)")
        out.append(_line("all coins", rs))
        out.append(_line("forward only", [r for r in rs if r["close"] > C.CROSS_LATE["forward_from"]]))
        for coin in C.CROSS["coins"]:
            sub = [r for r in rs if X.coin_of(r) == coin]
            if sub:
                out.append(_line(coin.upper(), sub))
        late = {r["tk"]: r for r in rs if r["status"] in ("won", "lost") and r["fills"].get("0")}
        both = [r for r in main if r["tk"] in late]
        if both:
            m = sum(r["pnl"]["0"]["app"] for r in both) / sum(r["pnl"]["0"]["app_cost"] for r in both)
            l_ = [late[r["tk"]] for r in both]
            lr = sum(r["pnl"]["0"]["app"] for r in l_) / sum(r["pnl"]["0"]["app_cost"] for r in l_)
            out.append(f"  same {len(both)} windows, live test (early) vs this stretch: {m:+.1%} vs {lr:+.1%}; "
                       f"bought the same side in {sum(late[r['tk']]['side'] == r['side'] for r in both)}")
        out.append("")
    out += ["Live test (first signal of the window, usually a minute or two in), for comparison", _line("all coins", main)]
    for coin in C.CROSS["coins"]:
        sub = [r for r in main if X.coin_of(r) == coin]
        if sub:
            out.append(_line(coin.upper(), sub))
    return "\n".join(out)
