"""Expected value of a leg after fees, stake sizing, and parlay construction."""
import itertools
import math

from . import config as C


def fee(price, rate=C.TAKER_FEE):
    return rate * price * (1 - price)


def price_leg(fair, price):
    """EV per contract and return on cost for buying at `price` as a taker."""
    cost = price + fee(price)
    ev = fair - cost
    return {"cost": round(cost, 4), "ev": round(ev, 4), "roi": round(ev / cost, 4)}


def maker_bid(fair):
    """Highest resting bid that still leaves the configured margin (whole cents)."""
    return math.floor((fair - C.MAKER_MARGIN - fee(fair, C.MAKER_FEE)) * 100 + 1e-9) / 100


def kelly_stake(fair, cost, bankroll=C.PAPER_BANKROLL):
    """Fractional Kelly for a binary contract, capped as a share of bankroll."""
    if cost >= 1 or fair <= cost:
        return 0.0
    f = (fair - cost) / (1 - cost) * C.KELLY_FRACTION
    return round(min(f, C.MAX_STAKE_PCT) * bankroll, 2)


def _combine(pool, sizes):
    out = []
    for n in sizes:
        for combo in itertools.combinations(pool, n):
            if len({l["player"] for l in combo}) < n:
                continue
            p = math.prod(l["fair"] for l in combo)
            price = math.prod(l["price"] for l in combo)
            out.append({"n": n, "legs": [l["id"] for l in combo], "p": round(p, 4),
                        "price": round(price, 4), "payout": round(1 / price, 3),
                        "same_game": len({l["game"] for l in combo}) < n,
                        "min_leg_p": round(min(l["fair"] for l in combo), 4), **price_leg(p, price)})
    return out


def _pool(legs, key):
    best = {}
    for l in legs:                                   # one rung per player and stat
        k = (l["player"], l["stat"])
        if k not in best or key(l) > key(best[k]):
            best[k] = l
    return sorted(best.values(), key=key, reverse=True)[:C.PARLAY_POOL]


def build_parlays(legs, sizes=(2, 3), keep=120):
    """Two rankings of 2- and 3-leg parlays.

    value: built from the legs with the best return after fees, ranked by return.
    hit:   built from the most probable legs regardless of price, ranked by hit
           probability. This is the "pick the likeliest legs" habit, kept as the baseline.

    Joint probability is the product of leg probabilities, which is only right for
    legs from different games; same-game combinations are flagged because their
    correlation is not modelled. The price is the product of leg asks: live combo
    trades on Kalshi clear within a few percent of that (see research/).
    """
    ok = [l for l in legs if l["usable"] and l["fair"] >= C.PARLAY_MIN_P and l["book"]["line"] is not None]

    def top(xs):                                     # cross-game first, a few same-game for reference
        cross = [x for x in xs if not x["same_game"]][:keep]
        return cross + [x for x in xs if x["same_game"]][:keep // 3]

    value, seen = [], set()
    for floor in (C.PARLAY_MIN_P, 0.75):             # a second pool so high-probability parlays are not crowded out
        xs = _combine(_pool([l for l in ok if l["fair"] >= floor], lambda l: l["roi"]), sizes)
        xs.sort(key=lambda x: x["roi"], reverse=True)
        for x in top(xs):
            if tuple(x["legs"]) not in seen:
                seen.add(tuple(x["legs"]))
                value.append(x)
    value.sort(key=lambda x: x["roi"], reverse=True)
    hit = _combine(_pool([l for l in ok if l["price"] <= 0.93], lambda l: l["fair"]), sizes)
    hit.sort(key=lambda x: x["p"], reverse=True)
    return {"value": value, "hit": top(hit)}
