"""Ratings against Kalshi's pre-tip prices (PLAN.md).

  python3 research/ncaamb_ratings/evaluate.py train     training season 2025-26: bet threshold T per market type and
                                                        the blend's coefficients (written to data/train_choice.json)
  python3 research/ncaamb_ratings/evaluate.py holdout   2026-27 to 12-29, once: refuses to run again if
                                                        data/holdout.txt exists (prints it instead)

Parameters come from data/chosen.json (the tuning result recorded in PLAN.md). Reads only local files.
"""
import collections
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ratings as R  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
HIGH = {"2", "4", "7", "8", "23"}          # ESPN conference ids: ACC, Big East, Big Ten, Big 12, SEC (checked below)
TS = [0.03, 0.05, 0.08, 0.12]
BANDS = [(0.15, 0.30), (0.30, 0.45), (0.45, 0.55), (0.55, 0.70), (0.70, 0.9001)]
STAKE = 10.0


def load(name):
    return json.load(open(os.path.join(DATA, name)))


def fee_c(p):
    return 0.07 * p * (1 - p)


def order(price):
    """Whole contracts for $10 at the ask with the fee rounded up to the cent per order: (n, cost)."""
    n = int(STAKE / (price + fee_c(price)))
    while n > 0:
        cost = n * price + math.ceil(round(0.07 * n * price * (1 - price) * 100, 6)) / 100
        if cost <= STAKE + 1e-9:
            return n, cost
        n -= 1
    return 0, 0.0


def valid(q):
    return q and q[0] is not None and q[1] is not None and 0 < q[0] < q[1] < 1 and q[1] - q[0] <= 0.06 + 1e-9


def tier(g):
    k = (g["home"]["conf"] in HIGH) + (g["away"]["conf"] in HIGH)
    return {2: "both high-major", 1: "one high-major", 0: "neither high-major"}[k]


def logit(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def predictions(season, chosen):
    games = load("games.json")
    d1 = R.d1_conferences(games)
    p = {k: chosen[k] for k in ("h", "C", "lam", "kappa", "rho")}
    q0 = dict(p, rho=0.0)
    prior = R.final_ratings(games, season - 2, q0, None, d1) if season - 2 >= 2025 else None
    prior = R.final_ratings(games, season - 1, p, prior, d1)
    preds, _ = R.season_preds(games, season, p, prior, d1)
    ok = {g["id"] for g in games if g["season"] == season and (season, g["home"]["conf"]) in d1
          and (season, g["away"]["conf"]) in d1}                      # Division I vs Division I only (PLAN.md)
    return games, {k: v for k, v in preds.items() if k in ok}


def rows(season, chosen, qkey="q60"):
    """Winner rows and spread rows for Kalshi games of a season with a valid quote."""
    games, preds = predictions(season, chosen)
    gid = {g["id"]: g for g in games}
    mt, qw = load("matched.json"), load("q_winner.json")
    qs, sc = load("q_spread.json"), load("spread_chosen.json")
    kres = {m["ticker"]: (1 if m["result"] == "yes" else 0) for m in load("k_SPREAD.json")}
    sig = chosen["sigma"]
    win, spr = [], collections.defaultdict(list)
    for suf, e in mt.items():
        if e["season"] != season or e["espn"] not in gid or e["espn"] not in preds:
            continue
        g = gid[e["espn"]]
        tk = e["home_mkt"] or e["away_mkt"]
        q = (qw.get(tk) or {}).get(qkey)
        if not valid(q):
            continue
        bid, ask = q[0], q[1]
        if not e["home_mkt"]:
            bid, ask = 1 - q[1], 1 - q[0]
        pred = preds[e["espn"]]
        y = 1 if g["hs"] > g["as"] else 0
        win.append({"game": suf, "date": g["date"], "pred": pred, "p": R.phi(pred / sig), "bid": bid, "ask": ask,
                    "mid": (bid + ask) / 2, "y": y, "tier": tier(g), "vol": (qw[tk] or {}).get("vol6h", 0.0),
                    "margin": g["hs"] - g["as"]})
    for tk, c in sc.items():
        e = mt.get(c["game"])
        if not e or e["season"] != season or e["espn"] not in preds:
            continue
        q = (qs.get(tk) or {}).get(qkey)
        if not valid(q):
            continue
        g = gid[e["espn"]]
        pred, L = preds[e["espn"]], c["L"]
        p_yes = R.phi((pred - L) / sig) if c["home_side"] else R.phi((-L - pred) / sig)
        cm, cs = chosen["spread_a"] * pred + chosen["spread_b"], chosen["spread_s"]      # secondary, calibrated margin
        p_cal = R.phi((cm - L) / cs) if c["home_side"] else R.phi((-L - cm) / cs)
        base = {"game": c["game"], "date": g["date"], "ticker": tk, "bid": q[0], "ask": q[1], "mid": (q[0] + q[1]) / 2,
                "y": kres.get(tk), "tier": tier(g)}
        spr[c["game"]].append(dict(base, p=p_yes, kind="spread"))
        spr[c["game"]].append(dict(base, p=p_cal, kind="spread_cal"))
    return win, spr


def bet_one(opts, T):
    """opts: [(p_yes, bid, ask, y)] for one game; best side with edge >= T and price 15-90c, or None."""
    best = None
    for p, bid, ask, y in opts:
        for side, pr, pw, won in (("yes", ask, p, y), ("no", 1 - bid, 1 - p, 1 - y)):
            if not (0.15 <= pr <= 0.90 + 1e-9):
                continue
            edge = pw - pr - fee_c(pr)
            if edge >= T and (best is None or edge > best["edge"]):
                n, cost = order(pr)
                if n:
                    best = {"side": side, "price": pr, "edge": edge, "n": n, "cost": cost, "pnl": n * won - cost,
                            "won": won, "pw": pw}
    return best


def bets(win, spr, T, kind):
    out = []
    if kind == "winner":
        for r in win:
            b = bet_one([(r["p"], r["bid"], r["ask"], r["y"])], T)
            if b:
                out.append(dict(b, date=r["date"], tier=r["tier"], vol=r["vol"], game=r["game"]))
    else:
        for game, rs in spr.items():
            rs = [r for r in rs if r["y"] is not None and r["kind"] == kind]
            if not rs:
                continue
            b = bet_one([(r["p"], r["bid"], r["ask"], r["y"]) for r in rs], T)
            if b:
                out.append(dict(b, date=rs[0]["date"], tier=rs[0]["tier"], game=game))
    return out


def boot(items, stat, n=2000, seed=7):
    """90% range of stat(items) resampling whole game days."""
    by = collections.defaultdict(list)
    for it in items:
        by[it["date"]].append(it)
    days = list(by)
    rnd = random.Random(seed)
    vals = []
    for _ in range(n):
        pick = []
        for _ in days:
            pick += by[rnd.choice(days)]
        v = stat(pick)
        if v is not None:
            vals.append(v)
    vals.sort()
    if not vals:
        return None, None
    return vals[int(0.05 * len(vals))], vals[int(0.95 * len(vals)) - 1]


def roi(bs):
    c = sum(b["cost"] for b in bs)
    return sum(b["pnl"] for b in bs) / c if c else None


def summ(bs, label):
    if not bs:
        return f"{label:28} bets 0"
    lo, hi = boot(bs, roi)
    won = sum(b["won"] for b in bs)
    exp_mkt = sum(b["price"] for b in bs)
    exp_mod = sum(b["pw"] for b in bs)
    return (f"{label:28} bets {len(bs):5}  won {won:5} (price {exp_mkt:7.1f}, model {exp_mod:7.1f})  "
            f"profit ${sum(b['pnl'] for b in bs):9.2f} on ${sum(b['cost'] for b in bs):9.2f}  "
            f"return {100 * roi(bs):+6.1f}% [{100 * lo:+.1f}, {100 * hi:+.1f}]")


def fit_logit(X, y, iters=25, ridge=1e-6):
    """Logistic regression by Newton's method; X rows include the constant. Returns coefficients."""
    k = len(X[0])
    b = [0.0] * k
    for _ in range(iters):
        g = [0.0] * k
        Hm = [[ridge if i == j else 0.0 for j in range(k)] for i in range(k)]
        for x, t in zip(X, y):
            z = sum(bi * xi for bi, xi in zip(b, x))
            z = max(-30, min(30, z))
            pr = 1 / (1 + math.exp(-z))
            w = pr * (1 - pr)
            for i in range(k):
                g[i] += (t - pr) * x[i]
                for j in range(k):
                    Hm[i][j] += w * x[i] * x[j]
        step = solve(Hm, g)
        b = [bi + si for bi, si in zip(b, step)]
        if max(abs(s) for s in step) < 1e-8:
            break
    return b


def solve(A, v):
    n = len(v)
    M = [row[:] + [v[i]] for i, row in enumerate(A)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[piv] = M[piv], M[c]
        for r in range(n):
            if r != c and M[c][c]:
                f = M[r][c] / M[c][c]
                M[r] = [a - f * b for a, b in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] if M[i][i] else 0.0 for i in range(n)]


def design(win):
    return [[1.0, logit(r["mid"]), logit(r["p"])] for r in win], [r["y"] for r in win]


def brier(ps, ys):
    return sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ps)


def ll(ps, ys):
    return -sum(math.log(min(max(p if y else 1 - p, 1e-9), 1)) for p, y in zip(ps, ys)) / len(ps)


def accuracy_block(win, blend, out):
    ys = [r["y"] for r in win]
    pm, pk = [r["p"] for r in win], [r["mid"] for r in win]
    pb = [1 / (1 + math.exp(-(blend[0] + blend[1] * logit(r["mid"]) + blend[2] * logit(r["p"])))) for r in win]
    out.append(f"games {len(win)}  home won {sum(ys)}")
    for name, ps in (("model", pm), ("Kalshi mid", pk), ("frozen blend", pb)):
        out.append(f"  {name:13} Brier {brier(ps, ys):.4f}  log-loss {ll(ps, ys):.4f}")
    d = [{"date": r["date"], "a": (r["p"] - r["y"]) ** 2 - (r["mid"] - r["y"]) ** 2} for r in win]
    lo, hi = boot(d, lambda it: sum(x["a"] for x in it) / len(it), n=1000)
    out.append(f"  Brier model minus Kalshi {sum(x['a'] for x in d) / len(d):+.4f} [{lo:+.4f}, {hi:+.4f}] (negative = model better)")


def regression_block(win, out, nboot=500):
    X, y = design(win)
    b = fit_logit(X, y)
    by = collections.defaultdict(list)
    for x, t, r in zip(X, y, win):
        by[r["date"]].append((x, t))
    days = list(by)
    rnd = random.Random(11)
    w = []
    for _ in range(nboot):
        xs, ts = [], []
        for _ in days:
            for x, t in by[rnd.choice(days)]:
                xs.append(x)
                ts.append(t)
        w.append(fit_logit(xs, ts, iters=12)[2])
    w.sort()
    out.append(f"  regression on logit(Kalshi mid), logit(model): const {b[0]:+.3f}, Kalshi {b[1]:+.3f}, "
               f"model {b[2]:+.3f} [90%: {w[int(.05 * len(w))]:+.3f}, {w[int(.95 * len(w)) - 1]:+.3f}] ({nboot} day resamples)")
    return b


def train():
    chosen = load("chosen.json")
    out = [f"TRAINING 2025-26, parameters {chosen}"]
    win, spr = rows(2026, chosen)
    out.append(f"winner rows {len(win)}, spread games {len(spr)} ({sum(len(v) for v in spr.values()) // 2} markets)")
    accuracy_block(win, [0, 1, 0], out)
    X, y = design(win)
    blend = fit_logit(X, y)
    out.append(f"  blend fit on training: const {blend[0]:+.4f}, Kalshi {blend[1]:+.4f}, model {blend[2]:+.4f}")
    choice = {"blend": blend}
    for kind in ("winner", "spread", "spread_cal"):
        best = None
        for T in TS:
            bs = bets(win, spr, T, kind)
            pnl = sum(b["pnl"] for b in bs)
            out.append(summ(bs, f"{kind} T={T}"))
            if best is None or pnl > best[1] - 1e-9:
                best = (T, pnl)
        choice[f"T_{kind}"] = best[0]
        out.append(f"  chosen T for {kind}: {best[0]} (highest training profit, ties to the larger T)")
    json.dump(choice, open(os.path.join(DATA, "train_choice.json"), "w"))
    txt = "\n".join(out)
    open(os.path.join(DATA, "train.txt"), "w").write(txt + "\n")
    print(txt)


def splits(bs, out, with_vol, cuts=None):
    for t in ("both high-major", "one high-major", "neither high-major"):
        out.append(summ([b for b in bs if b["tier"] == t], "  " + t))
    if with_vol and cuts:
        for i, name in enumerate(("lowest volume third", "middle volume third", "highest volume third")):
            lo = cuts[i - 1] if i else -1
            hi = cuts[i] if i < 2 else float("inf")
            out.append(summ([b for b in bs if lo < b["vol"] <= hi], "  " + name))
    for a, b_ in BANDS:
        out.append(summ([b for b in bs if a <= b["price"] < b_], f"  price {round(a * 100)}-{round(min(b_, .9) * 100)}c"))


def holdout():
    path = os.path.join(DATA, "holdout.txt")
    if os.path.exists(path):
        print(open(path).read())
        print("(holdout already evaluated; shown from data/holdout.txt)")
        return
    chosen, tc = load("chosen.json"), load("train_choice.json")
    out = [f"HOLDOUT 2026-27 to 2026-12-29, evaluated once. Parameters {chosen}; training choices {tc}"]
    for qkey, label in (("q60", "1 h before tip (primary)"), ("q5", "5 min before tip (secondary)")):
        win, spr = rows(2027, chosen, qkey)
        out.append(f"\n=== quote {label} ===")
        out.append(f"winner rows {len(win)}, spread games {len(spr)} ({sum(len(v) for v in spr.values()) // 2} markets)")
        accuracy_block(win, tc["blend"], out)
        if qkey == "q60":
            regression_block(win, out)
        vols = sorted(r["vol"] for r in win)
        cuts = [vols[len(vols) // 3], vols[2 * len(vols) // 3]] if vols else None
        out.append(f"  volume terciles cut at {cuts} contracts in the 6 h before tip")
        for kind in ("winner", "spread", "spread_cal"):
            T = tc[f"T_{kind}"]
            bs = bets(win, spr, T, kind)
            out.append(summ(bs, f"{kind} T={T} (chosen)"))
            splits(bs, out, kind == "winner", cuts)
            for T2 in TS:
                if T2 != T:
                    out.append(summ(bets(win, spr, T2, kind), f"  {kind} T={T2} (not chosen)"))
    txt = "\n".join(out)
    open(path, "w").write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    {"train": train, "holdout": holdout}[(sys.argv[1:] or ["train"])[0]]()
