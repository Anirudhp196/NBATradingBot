"""Did the public Tomatometer (as archived by the Wayback Machine) predict Kalshi's Rotten Tomatoes markets better
than Kalshi's own price at the same moment?

For each archived reading of a film's page (time s, score, review count) before Kalshi's close, and each strike k of
that film's ladder: the outcome (final score > k), Kalshi's YES bid/ask from the last hourly candle ending at or before
s (and the one ending at or before s + 1 h: the price a trader who saw the reading could still get), and three
predictions:
  naive  1 if the current score is above k (0.5 if equal),
  model  the current score plus a residual drawn from the other films' readings at a similar review count and time to
         close (leave one film out; residual = final - current score, scaled by sqrt(score*(100-score))),
  kalshi the mid.
Scores: Brier and log loss on the same pairs; 90% ranges resample whole films. Then a trading test: buy the side the
model favours when it beats the ask + taker fee by a margin, at the price an hour after the reading.

Run from the project folder: python3 research/sweep/entertainment/rt_compare.py
"""
import collections
import gzip
import json
import math
import os
import random
import sys

sys.path.insert(0, "research/sweep")
sys.path.insert(0, "research/sweep/entertainment")
import common as K
sys.path.insert(0, "research/sweep/entertainment")
import fetch_candles
import wb

HERE = os.path.dirname(os.path.abspath(__file__))
STALE = 3 * 3600
NB = [0, 10, 25, 50, 100, 175, 10 ** 6]                 # review-count buckets
TB = [0, 86400, 3 * 86400, 7 * 86400, 10 ** 9]          # time-to-close buckets


def bucket(x, edges):
    for i in range(len(edges) - 1):
        if edges[i] <= x < edges[i + 1]:
            return i
    return len(edges) - 2


def quote(cs, t, stale=STALE):
    last = None
    for c in cs:
        if c[0] <= t:
            last = c
        else:
            break
    if last is None or t - last[0] > stale or last[1] is None or last[2] is None or not (0 < last[1] < last[2] < 1):
        return None
    return last[1], last[2]


def load():
    with open(os.path.join(HERE, "rt_films.json")) as f:
        films = {r["event"]: r for r in json.load(f) if r.get("slug")}
    with open(os.path.join(HERE, "rt_captures.json")) as f:
        caps = json.load(f)
    with open(os.path.join(HERE, "markets.json")) as f:
        ms = [m for m in json.load(f) if m["type"] == "Rotten Tomatoes"]
    cand = fetch_candles.load_all()
    mk = collections.defaultdict(list)
    for m in ms:
        if m["event"] in films and m["ticker"] in cand and m.get("strike") is not None:
            mk[m["event"]].append(m)
    return films, caps, mk, cand


def readings(films, caps):
    """Valid readings per film: score present, before close; plus a check that the page is the right film: the
    reading nearest the close (within 3 days) must sit within 2 points of the final score the results imply."""
    out, bad = {}, []
    for e, f in films.items():
        rs = []
        for r in caps.get(e, []):
            sc = wb.score_of(r)
            t = wb.wb_ts(r["ts"])
            n = r.get("reviews") or r.get("ld_reviews")
            if sc is None or not n:
                continue
            rs.append(dict(t=t, score=sc, n=int(n), liked=r.get("liked"), not_liked=r.get("not_liked")))
        rs.sort(key=lambda r: r["t"])
        lo = -1 if f["lo"] is None else f["lo"]
        hi = 101 if f["hi"] is None else f["hi"]
        near = [r for r in rs if abs(r["t"] - f["close"]) < 72 * 3600]
        if not near:
            if rs:
                bad.append((e, f["slug"], "no reading within 3 days of close"))
            continue
        last = min(near, key=lambda r: abs(r["t"] - f["close"]))
        if not (lo - 2 < last["score"] <= hi + 2):
            bad.append((e, f["slug"], last["score"], lo, hi))
            continue
        out[e] = [r for r in rs if r["t"] < f["close"] - 1800]
    return out, bad


def final_of(f):
    if f.get("final") is not None:
        return f["final"]
    if f.get("lo") is not None and f.get("hi") is not None:
        return (f["lo"] + f["hi"]) / 2 + 0.5
    return None


def residuals(films, rd):
    """(event, n bucket, t bucket, z) for every reading of every film with a known final score."""
    out = []
    for e, rs in rd.items():
        fin = final_of(films[e])
        if fin is None:
            continue
        for r in rs:
            sd = math.sqrt(max(r["score"] * (100 - r["score"]), 100))
            out.append((e, bucket(r["n"], NB), bucket(films[e]["close"] - r["t"], TB), (fin - r["score"]) / sd))
    return out


def model_p(res, e, r, k, close):
    nb, tb = bucket(r["n"], NB), bucket(close - r["t"], TB)
    pool = [z for (e2, n2, t2, z) in res if e2 != e and n2 == nb and t2 == tb]
    if len(pool) < 15:
        pool = [z for (e2, n2, t2, z) in res if e2 != e and n2 == nb]
    if len(pool) < 15:
        return None
    sd = math.sqrt(max(r["score"] * (100 - r["score"]), 100))
    # final is an integer: "above k" means final >= k + 1; count a projected value within half a point as a half
    hit = 0.0
    for z in pool:
        v = r["score"] + z * sd
        hit += 1.0 if v > k + 0.5 else (0.5 if v > k - 0.5 else 0.0)
    return (hit + 0.5) / (len(pool) + 1)


def pairs(films, rd, mk, cand):
    res = residuals(films, rd)
    out = []
    for e, rs in rd.items():
        f = films[e]
        for r in rs:
            for m in mk.get(e, []):
                if m.get("open") and K.ts(m["open"]) > r["t"]:
                    continue
                cs = cand[m["ticker"]]
                q0, q1 = quote(cs, r["t"]), quote(cs, r["t"] + 3600)
                if not q0:
                    continue
                k = float(m["strike"])
                p = model_p(res, e, r, k, f["close"])
                if p is None:
                    continue
                out.append(dict(event=e, ticker=m["ticker"], t=r["t"], left=f["close"] - r["t"], n=r["n"],
                                score=r["score"], k=k, y=1 if m["result"] == "yes" else 0, bid0=q0[0], ask0=q0[1],
                                q1=q1, mid0=(q0[0] + q0[1]) / 2, naive=1.0 if r["score"] > k else (0.5 if r["score"] == k else 0.0),
                                model=p, close=f["close"]))
    return out, res


def brier(ps, ys):
    return sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ys)


def logloss(ps, ys):
    e = 1e-3
    return -sum(y * math.log(min(1 - e, max(e, p))) + (1 - y) * math.log(min(1 - e, max(e, 1 - p))) for p, y in zip(ps, ys)) / len(ys)


def boot_diff(rows, fa, fb, n=1000, seed=3):
    """Brier(a) - Brier(b) and its 90% range, resampling films."""
    g = collections.defaultdict(list)
    for r in rows:
        g[r["event"]].append(r)
    keys = list(g)
    rnd = random.Random(seed)
    sims = []
    for _ in range(n):
        s = [r for k in rnd.choices(keys, k=len(keys)) for r in g[k]]
        sims.append(brier([fa(r) for r in s], [r["y"] for r in s]) - brier([fb(r) for r in s], [r["y"] for r in s]))
    sims.sort()
    return (brier([fa(r) for r in rows], [r["y"] for r in rows]) - brier([fb(r) for r in rows], [r["y"] for r in rows]),
            sims[int(0.05 * n)], sims[int(0.95 * n) - 1])


def logit(p):
    p = min(0.995, max(0.005, p))
    return math.log(p / (1 - p))


def fit_logistic(X, y, iters=25, ridge=1e-3):
    """Plain Newton-Raphson logistic regression (intercept included in X)."""
    d = len(X[0])
    w = [0.0] * d
    for _ in range(iters):
        g = [0.0] * d
        Hm = [[0.0] * d for _ in range(d)]
        for x, t in zip(X, y):
            z = sum(a * b for a, b in zip(w, x))
            p = 1 / (1 + math.exp(-max(-30, min(30, z))))
            for i in range(d):
                g[i] += (t - p) * x[i]
                for j in range(d):
                    Hm[i][j] += p * (1 - p) * x[i] * x[j]
        for i in range(d):
            g[i] -= ridge * w[i]
            Hm[i][i] += ridge
        # solve Hm * step = g (Gaussian elimination)
        A = [row[:] + [g[i]] for i, row in enumerate(Hm)]
        for c in range(d):
            piv = max(range(c, d), key=lambda r: abs(A[r][c]))
            A[c], A[piv] = A[piv], A[c]
            for r in range(d):
                if r != c and A[c][c]:
                    fct = A[r][c] / A[c][c]
                    A[r] = [a - fct * b for a, b in zip(A[r], A[c])]
        step = [A[i][d] / A[i][i] if A[i][i] else 0 for i in range(d)]
        w = [a + b for a, b in zip(w, step)]
    return w


def combined_lofo(rows):
    """Leave one film out: y ~ logit(kalshi mid) + logit(model). Returns predictions and the full-sample weights."""
    films = sorted({r["event"] for r in rows})
    X = lambda r: [1.0, logit(r["mid0"]), logit(r["model"])]
    pred = {}
    for f in films:
        tr = [r for r in rows if r["event"] != f]
        w = fit_logistic([X(r) for r in tr], [r["y"] for r in tr])
        for i, r in enumerate(rows):
            if r["event"] == f:
                z = sum(a * b for a, b in zip(w, X(r)))
                pred[id(r)] = 1 / (1 + math.exp(-z))
    wall = fit_logistic([X(r) for r in rows], [r["y"] for r in rows])
    return pred, wall


def trades(rows, margin, first_only=True):
    """Buy the side the model favours at the price an hour after the reading when model - (ask + fee) >= margin."""
    out, seen = [], set()
    for r in sorted(rows, key=lambda r: r["t"]):
        if not r["q1"]:
            continue
        bid, ask = r["q1"]
        if ask - bid > 0.06:
            continue
        for side, p, px, win in (("YES", r["model"], ask, r["y"]), ("NO", 1 - r["model"], 1 - bid, 1 - r["y"])):
            cost = px + K.taker_fee(px)
            if p - cost >= margin and 0.02 <= px <= 0.98:
                key = (r["ticker"], side)
                if first_only and key in seen:
                    continue
                seen.add(key)
                out.append(dict(event=r["event"], side=side, px=px, cost=cost, win=win, p=p, t=r["t"], close=r["close"]))
    return out


def roi_boot(ts, n=1000, seed=5):
    if not ts:
        return None
    g = collections.defaultdict(list)
    for t in ts:
        g[t["event"]].append(t)
    keys = list(g)
    rnd = random.Random(seed)
    f = lambda s: (sum(t["win"] for t in s) - sum(t["cost"] for t in s)) / sum(t["cost"] for t in s)
    sims = sorted(f([t for k in rnd.choices(keys, k=len(keys)) for t in g[k]]) for _ in range(n))
    cut = sorted(t["close"] for t in ts)[len(ts) // 2]
    h1 = [t for t in ts if t["close"] < cut]
    h2 = [t for t in ts if t["close"] >= cut]
    return dict(n=len(ts), films=len(keys), won=sum(t["win"] for t in ts), exp=round(sum(t["p"] for t in ts), 1),
                avg_px=round(sum(t["px"] for t in ts) / len(ts), 3), roi=f(ts), lo=sims[int(0.05 * n)],
                hi=sims[int(0.95 * n) - 1], h1=f(h1) if h1 else None, h2=f(h2) if h2 else None)


def main():
    films, caps, mk, cand = load()
    rd, bad = readings(films, caps)
    out = []
    P = lambda *a: out.append(" ".join(str(x) for x in a))
    P(f"films with a page found: {len(films)}; with readings and markets: {sum(1 for e in rd if rd[e] and mk.get(e))};"
      f" dropped as inconsistent with the result: {len(bad)} {bad}")
    nread = sum(len(v) for v in rd.values())
    P(f"readings before close (score shown): {nread}")
    # drift of the score toward the final, by review count
    P("\nScore drift: final minus the score at the reading, by review count at the reading")
    P("  reviews   readings films  mean   median  |drift|>=3  |drift|>=5")
    for i in range(len(NB) - 1):
        ds, fs = [], set()
        for e, rs in rd.items():
            fin = final_of(films[e])
            if fin is None:
                continue
            for r in rs:
                if NB[i] <= r["n"] < NB[i + 1]:
                    ds.append(fin - r["score"])
                    fs.add(e)
        if ds:
            ds.sort()
            P(f"  {NB[i]:>4}-{NB[i + 1] if NB[i + 1] < 10 ** 6 else '':<5} {len(ds):6} {len(fs):5}  {sum(ds) / len(ds):+5.1f}  {ds[len(ds) // 2]:+5.1f}"
              f"  {100 * sum(abs(d) >= 3 for d in ds) / len(ds):6.0f}%  {100 * sum(abs(d) >= 5 for d in ds) / len(ds):6.0f}%")
    # one number per reading: how far was the archived score, and how far was Kalshi's ladder median, from the final?
    from rt_horizons import implied_median
    errs = []
    for e, rs in rd.items():
        fin = final_of(films[e])
        if fin is None:
            continue
        for r in rs:
            pts = []
            for m in mk.get(e, []):
                if m.get("open") and K.ts(m["open"]) > r["t"]:
                    continue
                q = quote(cand[m["ticker"]], r["t"])
                if q and q[1] - q[0] <= 0.10 + 1e-9:
                    pts.append((float(m["strike"]), (q[0] + q[1]) / 2))
            md = implied_median(pts) if pts else None
            if md is not None:
                errs.append(dict(event=e, n=r["n"], left=films[e]["close"] - r["t"], rt=abs(r["score"] - fin),
                                 k=abs(md - fin), rt_signed=fin - r["score"], k_signed=fin - md))
    if errs:
        P("\nDistance from the final score, per reading: the archived Tomatometer vs Kalshi's ladder median at that hour")
        P("  readings  films   reviews   mean |error|: Tomatometer  Kalshi   difference [90%, films resampled]   final - TM  final - Kalshi")
        for lo, hi, lab in ((0, 10 ** 6, "all"), (0, 50, "< 50"), (50, 100, "50-99"), (100, 10 ** 6, "100+")):
            xs = [x for x in errs if lo <= x["n"] < hi]
            if len(xs) < 10:
                continue
            g = collections.defaultdict(list)
            for x in xs:
                g[x["event"]].append(x)
            keys = list(g)
            rnd = random.Random(8)
            sims = []
            for _ in range(1000):
                smp = [x for k in rnd.choices(keys, k=len(keys)) for x in g[k]]
                sims.append(sum(x["rt"] - x["k"] for x in smp) / len(smp))
            sims.sort()
            P(f"  {len(xs):8} {len(keys):6}   {lab:7}   {sum(x['rt'] for x in xs) / len(xs):19.2f}  {sum(x['k'] for x in xs) / len(xs):6.2f}"
              f"   {sum(x['rt'] - x['k'] for x in xs) / len(xs):+.2f} [{sims[50]:+.2f}, {sims[949]:+.2f}]"
              f"               {sum(x['rt_signed'] for x in xs) / len(xs):+.2f}       {sum(x['k_signed'] for x in xs) / len(xs):+.2f}")
    rows, res = pairs(films, rd, mk, cand)
    tight = [r for r in rows if r["ask0"] - r["bid0"] <= 0.06]
    unsure = [r for r in tight if 0.05 <= r["mid0"] <= 0.95]
    P(f"\nreading x strike pairs with a Kalshi quote: {len(rows)}; spread <= 6c: {len(tight)}; of those with the mid"
      f" 5-95c: {len(unsure)} ({len({r['event'] for r in unsure})} films)")
    pred, wall = combined_lofo(unsure) if len(unsure) > 50 else ({}, None)
    for name, rs in (("all strikes, spread <= 6c", tight), ("Kalshi mid 5-95c", unsure)):
        if not rs:
            continue
        ys = [r["y"] for r in rs]
        P(f"\n{name}: n = {len(rs)} pairs, {len({r['event'] for r in rs})} films")
        P("  predictor                          Brier    log loss")
        for lab, f in (("Kalshi mid at the reading", lambda r: r["mid0"]),
                       ("Kalshi mid 1 h later", lambda r: (r["q1"][0] + r["q1"][1]) / 2 if r["q1"] else r["mid0"]),
                       ("Tomatometer, naive (score > k)", lambda r: r["naive"]),
                       ("Tomatometer + drift model", lambda r: r["model"])):
            ps = [f(r) for r in rs]
            P(f"  {lab:34} {brier(ps, ys):.4f}   {logloss(ps, ys):.4f}")
        if rs is unsure and pred:
            ps = [pred[id(r)] for r in rs]
            P(f"  {'combined (LOFO logistic)':34} {brier(ps, ys):.4f}   {logloss(ps, ys):.4f}"
              f"   weights: const {wall[0]:+.2f}, logit(mid) {wall[1]:+.2f}, logit(model) {wall[2]:+.2f}")
        d = boot_diff(rs, lambda r: r["model"], lambda r: r["mid0"])
        P(f"  Brier(model) - Brier(Kalshi mid): {d[0]:+.4f} [90%: {d[1]:+.4f}, {d[2]:+.4f}]")
        d = boot_diff(rs, lambda r: r["naive"], lambda r: r["mid0"])
        P(f"  Brier(naive) - Brier(Kalshi mid): {d[0]:+.4f} [90%: {d[1]:+.4f}, {d[2]:+.4f}]")
    # by review count and time left, Kalshi mid 5-95c
    P("\nBy review count at the reading (Kalshi mid 5-95c): Brier Kalshi / model, pairs, films")
    for i in range(len(NB) - 1):
        rs = [r for r in unsure if NB[i] <= r["n"] < NB[i + 1]]
        if len(rs) >= 20:
            ys = [r["y"] for r in rs]
            P(f"  {NB[i]:>4}+ reviews: {brier([r['mid0'] for r in rs], ys):.4f} / {brier([r['model'] for r in rs], ys):.4f}"
              f"  n = {len(rs)}, {len({r['event'] for r in rs})} films")
    P("By time to close:")
    for i in range(len(TB) - 1):
        rs = [r for r in unsure if TB[i] <= r["left"] < TB[i + 1]]
        if len(rs) >= 20:
            ys = [r["y"] for r in rs]
            P(f"  {TB[i] / 86400:>4.0f}-{TB[i + 1] / 86400 if TB[i + 1] < 10 ** 8 else 99:.0f} d: {brier([r['mid0'] for r in rs], ys):.4f} / "
              f"{brier([r['model'] for r in rs], ys):.4f}  n = {len(rs)}, {len({r['event'] for r in rs})} films")
    # where they disagree
    P("\nWhere the model and Kalshi's mid disagree (mid 5-95c, spread <= 6c):")
    P("  model - mid      pairs  films  avg mid  avg model  outcome rate")
    for lo, hi in ((-1, -0.15), (-0.15, -0.05), (-0.05, 0.05), (0.05, 0.15), (0.15, 1)):
        rs = [r for r in unsure if lo <= r["model"] - r["mid0"] < hi]
        if rs:
            P(f"  {lo:+.2f} to {hi:+.2f}  {len(rs):6} {len({r['event'] for r in rs}):5}   {sum(r['mid0'] for r in rs) / len(rs):.3f}    "
              f"{sum(r['model'] for r in rs) / len(rs):.3f}     {sum(r['y'] for r in rs) / len(rs):.3f}")
    P("\nTrading test: buy the side the model favours at the price an hour after the reading (first signal per market"
      " and side; taker fee; spread <= 6c)")
    P("  margin  trades films  won  model-exp  avg px   return   90% range         1st half  2nd half")
    for mg in (0.03, 0.05, 0.10, 0.15):
        b = roi_boot(trades(rows, mg))
        if b:
            f = lambda x: "   -  " if x is None else f"{100 * x:+6.1f}%"
            P(f"  {mg:.2f}   {b['n']:6} {b['films']:5} {b['won']:4}  {b['exp']:8}   {b['avg_px']:.3f}  {f(b['roi'])}  [{f(b['lo'])}, {f(b['hi'])}]"
              f"  {f(b['h1'])}  {f(b['h2'])}")
    # was a Tomatometer public 7 days before close? (the 7-day fade in rt_horizons.py, split by that)
    P("\nThe 7-day fade (buy NO on strikes with YES mid 45-80c) split by whether the archive shows a score 7 days out")
    status = {}
    for e, f in films.items():
        t7 = f["close"] - 7 * 86400
        rs = []
        for r in caps.get(e, []):
            t = wb.wb_ts(r["ts"])
            rs.append((t, wb.score_of(r)))
        if any(sc is not None and t <= t7 for t, sc in rs):
            status[e] = "score public"
        elif any(sc is None and t7 <= t <= t7 + 2 * 86400 for t, sc in rs):
            status[e] = "no score yet"
    with open(os.path.join(HERE, "markets.json")) as fh:
        allm = [m for m in json.load(fh) if m["type"] == "Rotten Tomatoes" and m["event"] in films]
    groups = collections.defaultdict(list)
    for m in allm:
        if m["ticker"] not in cand:
            continue
        t = films[m["event"]]["close"] - 7 * 86400
        if (m.get("open") and K.ts(m["open"]) > t) or K.ts(m["close"]) <= t:
            continue
        q = quote(cand[m["ticker"]], t, stale=86400)
        if not q or q[1] - q[0] > 0.06 + 1e-9:
            continue
        if 0.45 <= (q[0] + q[1]) / 2 < 0.80:
            px = 1 - q[0]
            groups[status.get(m["event"], "unknown")].append(dict(event=m["event"], win=0 if m["result"] == "yes" else 1,
                                                                   cost=px + K.taker_fee(px), px=px, p=1 - (q[0] + q[1]) / 2,
                                                                   t=t, close=films[m["event"]]["close"]))
    P("  status          quotes films  NO won  NO mid  return   90% range")
    for k in ("no score yet", "score public", "unknown"):
        b = roi_boot(groups.get(k, []))
        if b:
            f = lambda x: "   -  " if x is None else f"{100 * x:+6.1f}%"
            P(f"  {k:14}  {b['n']:6} {b['films']:5}  {b['won'] / b['n']:6.1%}  {b['exp'] / b['n']:.3f}  {f(b['roi'])}  [{f(b['lo'])}, {f(b['hi'])}]")
    text = "\n".join(out)
    with open(os.path.join(HERE, "rt_compare.txt"), "w") as fh:
        fh.write(text)
    with open(os.path.join(HERE, "rt_pairs.json"), "w") as fh:
        json.dump([{k: v for k, v in r.items()} for r in rows], fh)
    print(text)


if __name__ == "__main__":
    main()
