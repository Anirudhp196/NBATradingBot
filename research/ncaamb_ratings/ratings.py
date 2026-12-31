"""Power ratings for men's college basketball, recomputed each morning from earlier games only (form fixed in PLAN.md).

margin_home = r_home - r_away + h * (not neutral) + error, margins capped at +-C, game weights halving every lam days,
ridge prior pulling each team toward rho * its final rating last season with strength kappa (full-weight games).
Non-Division-I opponents are pooled as one team. Solved by Gauss-Seidel sweeps warm-started from the previous day.

season_preds(games, season, params, prior) -> ({game id: pred margin}, final ratings)
"""
import collections
import math
import statistics

POOL = "nonD1"
_N = statistics.NormalDist()


def d1_conferences(games):
    """(season, conference id) pairs that are Division I: conferences whose teams play at least 6 games against each
    other that season, or that hold a team that was Division I the season before (early in a season, before
    conference play, the first test alone misses most conferences)."""
    c = collections.Counter()
    for g in games:
        a, b = g["home"]["conf"], g["away"]["conf"]
        if a and a == b:
            c[(g["season"], a)] += 1
    out = {k for k, n in c.items() if n >= 6}
    for s in sorted({g["season"] for g in games}):
        prev = {t["id"] for g in games if g["season"] == s - 1 for t in (g["home"], g["away"]) if (s - 1, t["conf"]) in out}
        for g in games:
            if g["season"] == s:
                for t in (g["home"], g["away"]):
                    if t["id"] in prev and t["conf"]:
                        out.add((s, t["conf"]))
    return out


def team_key(t, season, d1):
    return t["id"] if (season, t["conf"]) in d1 else POOL


def day_num(ds):
    import datetime as dt
    return dt.date(int(ds[:4]), int(ds[4:6]), int(ds[6:])).toordinal()


def season_preds(games, season, p, prior=None, d1=None, tol=0.005, max_sweeps=60, record=None):
    """p: dict h, C, lam (None = no decay), kappa, rho. prior: {team: rating} from last season (None = all 0).
    Returns ({game id: predicted home margin}, {team: final rating}). record(day, ratings) is called each morning."""
    gs = sorted((g for g in games if g["season"] == season), key=lambda g: (g["date"], g["tip"]))
    h, C, lam, kappa, rho = p["h"], p["C"], p["lam"], p["kappa"], p["rho"]
    prior = prior or {}
    teams = {}
    for g in gs:
        for side in ("home", "away"):
            teams.setdefault(team_key(g[side], season, d1), None)
    idx = {t: i for i, t in enumerate(teams)}
    n = len(idx)
    target = [rho * prior.get(t, 0.0) for t in idx]
    r = list(target)
    adj = [[] for _ in range(n)]           # per team: [opp index, signed margin, day]
    preds = {}
    by_day = collections.defaultdict(list)
    for g in gs:
        by_day[g["date"]].append(g)
    for ds in sorted(by_day):
        D = day_num(ds)
        if adj and any(adj):
            if lam:
                f = [0.5 ** ((D - d) / lam) for d in range(D - 400, D + 1)]   # decay table by age
                base = D - 400
            for sweep in range(max_sweeps):
                big = 0.0
                for i in range(n):
                    a = adj[i]
                    if not a:
                        continue
                    num = kappa * target[i]
                    den = kappa
                    if lam:
                        for j, m, d in a:
                            w = f[d - base]
                            num += w * (m + r[j])
                            den += w
                    else:
                        for j, m, d in a:
                            num += m + r[j]
                            den += 1.0
                    v = num / den
                    ch = abs(v - r[i])
                    if ch > big:
                        big = ch
                    r[i] = v
                if big < tol:
                    break
        if record:
            record(ds, {t: r[idx[t]] for t in idx})
        for g in by_day[ds]:
            hi = idx[team_key(g["home"], season, d1)]
            ai = idx[team_key(g["away"], season, d1)]
            preds[g["id"]] = r[hi] - r[ai] + (0 if g["neutral"] else h)
        for g in by_day[ds]:                 # games of this day join the fit for tomorrow
            hi = idx[team_key(g["home"], season, d1)]
            ai = idx[team_key(g["away"], season, d1)]
            m = g["hs"] - g["as"]
            if C:
                m = max(-C, min(C, m))
            m -= 0 if g["neutral"] else h
            adj[hi].append((ai, m, D))       # r_home ~ m + r_away
            adj[ai].append((hi, -m, D))      # r_away ~ r_home - m
    return preds, {t: r[idx[t]] for t in idx}


def final_ratings(games, season, p, prior=None, d1=None, tol=1e-4):
    """Ratings the morning after the season's last game (for next season's prior)."""
    gs = [g for g in games if g["season"] == season]
    last = max(g["date"] for g in gs)
    import datetime as dt
    nxt = (dt.date(int(last[:4]), int(last[4:6]), int(last[6:])) + dt.timedelta(days=1)).strftime("%Y%m%d")
    fake = {"id": "__end__", "season": season, "date": nxt, "tip": 0, "neutral": True, "hs": 0, "as": 0,
            "home": gs[0]["home"], "away": gs[0]["away"]}
    out = {}

    def rec(ds, rt):
        if ds == nxt:
            out.update(rt)
    season_preds(gs + [fake], season, p, prior, d1, tol=tol, record=rec)
    return out


def phi(x):
    return _N.cdf(x)


def logloss(preds, outcomes, sigma):
    s = 0.0
    for x, y in zip(preds, outcomes):
        q = min(max(phi(x / sigma), 1e-9), 1 - 1e-9)
        s -= math.log(q) if y else math.log(1 - q)
    return s / len(preds)


def fit_sigma(preds, outcomes, lo=4.0, hi=30.0):
    """Maximum-likelihood sigma for P(home wins) = Phi(pred / sigma), golden-section search."""
    g = (math.sqrt(5) - 1) / 2
    a, b = lo, hi
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = logloss(preds, outcomes, c), logloss(preds, outcomes, d)
    while b - a > 0.01:
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = logloss(preds, outcomes, c)
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = logloss(preds, outcomes, d)
    s = (a + b) / 2
    return s, logloss(preds, outcomes, s)
