"""Grid search of the rating parameters on the 2025-26 season's game outcomes only (PLAN.md): log-loss of
P(home wins) = Phi(pred / sigma) over every Division I vs Division I game, sigma fit by maximum likelihood.
No Kalshi price is read here.

Saves data/tune.json (every combination) and prints the best ten.
Run from the project folder:  python3 research/ncaamb_ratings/tune.py [workers]
"""
import itertools
import json
import multiprocessing as mp
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ratings as R  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
GRID = {"h": [2, 3, 4], "C": [15, 20, 25, None], "lam": [30, 60, None], "kappa": [1, 3, 6], "rho": [0.5, 0.7, 0.85]}
TRAIN, PRIOR_SEASON = 2026, 2025

_G = _D1 = None


def _init():
    global _G, _D1
    _G = json.load(open(os.path.join(DATA, "games.json")))
    _D1 = R.d1_conferences(_G)


def is_d1(g, d1):
    return (g["season"], g["home"]["conf"]) in d1 and (g["season"], g["away"]["conf"]) in d1


def run(base):
    h, C, lam, kappa = base
    p = {"h": h, "C": C, "lam": lam, "kappa": kappa, "rho": 0.0}
    prior = R.final_ratings(_G, PRIOR_SEASON, p, None, _D1)
    out = []
    tr = [g for g in _G if g["season"] == TRAIN and is_d1(g, _D1)]
    ys = [1 if g["hs"] > g["as"] else 0 for g in tr]
    for rho in GRID["rho"]:
        q = dict(p, rho=rho)
        preds, _ = R.season_preds(_G, TRAIN, q, prior, _D1)
        xs = [preds[g["id"]] for g in tr]
        sigma, ll = R.fit_sigma(xs, ys)
        out.append(dict(q, sigma=round(sigma, 3), logloss=round(ll, 5), n=len(xs)))
    return out


def main():
    workers = int((sys.argv[1:] or ["4"])[0])
    bases = list(itertools.product(GRID["h"], GRID["C"], GRID["lam"], GRID["kappa"]))
    t0 = time.time()
    res = []
    with mp.Pool(workers, initializer=_init) as pool:
        for i, r in enumerate(pool.imap_unordered(run, bases), 1):
            res += r
            if i % 9 == 0:
                print(f"{i}/{len(bases)}  {time.time() - t0:.0f} s", flush=True)
    res.sort(key=lambda r: r["logloss"])
    json.dump(res, open(os.path.join(DATA, "tune.json"), "w"), indent=0)
    for r in res[:10]:
        print(r)
    print("worst", res[-1])


if __name__ == "__main__":
    main()
