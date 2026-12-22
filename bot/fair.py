"""Turn a sportsbook's prop prices into fair (no-vig) probabilities for every 'N+' rung.

The two-sided over/under at the main line is de-vigged directly. The one-sided
milestone ladder ("20+", "25+"...) cannot be, so its vig is measured at the main
line, where the same event is priced both ways, and removed from every other rung.

DraftKings' milestone vig is close to a constant number of probability points
(about 3.3) across the ladder, a little less on longshots and a little more on
heavy favourites -- measured against Kalshi mid prices on the 2026-12-22 slate
(589 rungs, see research/). A constant odds ratio fits badly: it leaves 2-4 points
of vig in the extreme rungs and produces dozens of false edges.
"""
import math
import statistics
from collections import defaultdict

DEFAULT_VIG = 0.033   # typical milestone vig in probability points


def _strip(raw, vig):
    """Remove the vig from one milestone price, scaled by where it sits on the ladder."""
    scale = min(1.0, 0.4 + 5 * raw) if raw < 0.5 else 1.0 + 2 * max(0.0, raw - 0.8)
    return min(max(raw - vig * scale, raw * 0.5, 0.003), 0.995)


def am2p(american):
    a = float(american)
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def _logit(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def _athlete(item):
    ref = item.get("athlete", {}).get("$ref", "")
    return ref.split("/athletes/")[1].split("?")[0] if "/athletes/" in ref else None


def build_ladders(items, stats_cfg):
    """(athlete_id, stat) -> {fair: {k: p}, line, p_over, open_line, open_p_over, hold, c (vig in points)}"""
    ou, ms = defaultdict(list), defaultdict(dict)
    names = {}
    for key, cfg in stats_cfg.items():
        names[cfg["ou"]] = (key, "ou")
        names[cfg["ms"]] = (key, "ms")
    for it in items:
        hit = names.get(it.get("type", {}).get("name"))
        aid = _athlete(it)
        if not hit or not aid:
            continue
        try:
            price = am2p(it["odds"]["american"]["value"])
            target = float(it["current"]["target"]["value"])
        except (KeyError, TypeError, ValueError):
            continue
        if hit[1] == "ou":
            op = it["odds"]["american"].get("open")
            ou[(aid, hit[0])].append({"line": target, "p": price,
                                      "open_p": am2p(op) if op else None,
                                      "open_line": it.get("open", {}).get("target", {}).get("value")})
        else:
            ms[(aid, hit[0])][int(round(target))] = price

    raw = {}
    for key in set(ou) | set(ms):
        pair, rungs = ou.get(key, []), ms.get(key, {})
        lad = {"line": None, "p_over": None, "open_line": None, "open_p_over": None, "hold": None, "c": None}
        if len(pair) == 2 and pair[0]["line"] == pair[1]["line"]:
            k0 = int(math.floor(pair[0]["line"])) + 1
            over, under = pair
            # ESPN lists over first; when the matching milestone exists, use it to confirm.
            if k0 in rungs and abs(pair[1]["p"] - rungs[k0]) < abs(pair[0]["p"] - rungs[k0]):
                over, under = under, over
            lad.update(line=over["line"], k0=k0, p_over=over["p"] / (over["p"] + under["p"]),
                       hold=over["p"] + under["p"] - 1, open_line=over["open_line"])
            if over["open_p"] and under["open_p"]:
                lad["open_p_over"] = over["open_p"] / (over["open_p"] + under["open_p"])
            if k0 in rungs and 0.15 < rungs[k0] < 0.85:
                lad["c"] = min(max(rungs[k0] - lad["p_over"], 0.01), 0.07)
        raw[key] = (lad, rungs)

    by_stat = defaultdict(list)
    for (aid, stat), (lad, _) in raw.items():
        if lad["c"]:
            by_stat[stat].append(lad["c"])
    out = {}
    for (aid, stat), (lad, rungs) in raw.items():
        c = lad["c"] or (statistics.median(by_stat[stat]) if by_stat[stat] else DEFAULT_VIG)
        fair = {k: _strip(p, c) for k, p in rungs.items() if 0.005 < p < 0.995}
        if lad["p_over"] is not None:
            fair[lad["k0"]] = lad["p_over"]
        ks = sorted(fair)
        for a, b in zip(ks, ks[1:]):                 # probabilities must fall as the threshold rises
            fair[b] = min(fair[b], fair[a])
        lad["fair"], lad["c_used"] = fair, c
        out[(aid, stat)] = lad
    return out


def fair_at(ladder, k):
    """Fair probability of 'k or more'. Returns (p, source) or (None, None) outside the ladder."""
    fair = ladder["fair"]
    if k in fair:
        return fair[k], "exact"
    lo = max((x for x in fair if x < k), default=None)
    hi = min((x for x in fair if x > k), default=None)
    if lo is None or hi is None:
        return None, None
    w = (k - lo) / (hi - lo)
    z = _logit(fair[lo]) * (1 - w) + _logit(fair[hi]) * w
    return 1 / (1 + math.exp(-z)), "interp"
