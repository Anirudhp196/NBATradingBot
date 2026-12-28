"""Simulated real orders on the fast recorder (owner's request 2026-12-25 ~16:20 ET: "simulate buying exactly at the gap
like we did with real money so we can simulate over the course of the next few days without real money").

Paper only: nothing here sends an order or touches the network. `Sim` plugs into the recorder where bot.fastlive.Live
does and, at every gap, makes the order the real test made (fastlive.plan with config.CROSS_PROBE: the side Kalshi
favours, immediate-or-cancel, limit = best offer + 1c with price + API fee at least 2 points under Kalshi's chance,
$0.20 sized at the worst case) under the same rules: one filled order a 15-minute window across coins, each new gap
in a window tries again until one fills, at most one try every 2 s per coin. Filled orders settle from Kalshi's
result like the real ones (fee 0.0695 rounded up to the cent, as the real test counted it).

Whether an order fills. Polymarket's public feed reaches this Mac ~0.05 s after its engine changes, and its engine
pulls offers before the feed shows that, so "shares at our limit when the order would have arrived" (~0.07 s after
the gap opened) is far too kind: it would have filled 205 of the 215 real orders, which filled 11. Calibrated on
those 215 orders' traces (data/crypto_fast/live_timing.jsonl, 2026-12-24 23:40 to 12-25 15:49 ET): an order fills
only if the feed showed enough shares at or under its limit on every tick from the gap opening to `decide_s` 0.2 s
after it, and then at that tick's prices. On the real orders that rule fills 16: 10 of the 11 that really filled,
6 that did not; it misses 1 real fill. So it errs toward filling; read its fill count as an upper bound.

Each try also records what a `big_stake` ($10) order at the same limit would have got from that tick's book (the
shares the feed showed, so the real engine would have had fewer) and the trace of our side's book for `watch_s`,
so the result can be re-scored later with another rule. File data/crypto_fast/sim.json (`load`, rewritten on change).
"""
import datetime as dt
import json
import math
import os
import time

from . import config as C
from .crossfollow import fee, mids, side_levels
from .fastlive import cents_up, plan
from .net import DATA

DIR = os.path.join(DATA, "crypto_fast")
PATH = os.path.join(DIR, "sim.json")
TRACES = os.path.join(DIR, "sim_trace.jsonl")      # {id, trace: [[s after the gap, best offer, shares at limit, Kalshi up mid]]}


def cfg():
    return C.CROSS_SIM


def load(path=None):
    try:
        with open(path or PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def save(rows, path=None):
    path = path or PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(rows, f, separators=(",", ":"))
    os.replace(tmp, path)


def walk(levels, limit, qty=None, dollars=None, rate=0.0695):
    """Buy from `levels` (cheapest first) at or under `limit`: `qty` shares, or as many as `dollars` buys fee included
    (unrounded); returns (shares, cost without the fee)."""
    got = cost = 0.0
    left = dollars
    for p, q in levels:
        if p > limit + 1e-9:
            break
        take = q if qty is None else min(q, qty - got)
        if left is not None:
            take = min(take, left / (p + fee(p, rate)))
            left -= take * (p + fee(p, rate))
        if take <= 1e-9:
            break
        got, cost = got + take, cost + take * p
    return round(got, 4), round(cost, 4)


class Sim:
    """The recorder's order step, simulated: prepare(), send(), observe(), poll(), settle() like fastlive.Live."""
    key, name, tag = "sim", "with simulated orders (paper)", "simulated order"

    def __init__(self, path=None, out=print, L=None, traces=None):
        self.path, self.traces, self.out, self.halt = path or PATH, traces or TRACES, out, False
        self.L = L or cfg()
        self.rows = load(self.path)
        self._last_try, self._done, self._watch = {}, [], {}
        stale = [r for r in self.rows if r["state"] == "watching"]
        for r in stale:                          # a restart lost its ticks: such a try cannot be judged
            r.update(state="no data", filled=0.0)
        if stale:
            save(self.rows, self.path)

    def _window_taken(self, close):
        return any(r["close"] == close and (r["filled"] or r["state"] == "watching") for r in self.rows)

    def prepare(self, row, snap, now=None, side=None):
        now = time.time() if now is None else now
        L = self.L
        coin = row.get("coin", "btc")
        side = side or row["side"]
        if now - self._last_try.get(coin, -1e18) < L["min_attempt_gap_s"] - 1e-9:
            return None
        if self._window_taken(row["close"]):
            return None
        p = plan(snap, side, dict(C.CROSS_PROBE, stake=L["stake"]))
        if "skip" in p:
            return None
        self._last_try[coin] = now
        return dict(p, coin=coin, tk=row["tk"], slug=row["slug"], close=row["close"])

    def send(self, order, row, snap=None):
        t = snap["t"] if snap else row["t_signal"]
        m = mids(snap) if snap else None
        k_up = m[0] if m else row["k_mid"]
        r = {"id": f"{order['tk']}:{order['side']}:{int(t * 1000)}", "coin": order["coin"], "tk": order["tk"],
             "close": order["close"], "side": order["side"], "t_signal": round(t, 3),
             "left_s": round(order["close"] - t), "limit": order["limit"], "count": order["count"],
             "best0": order["best"], "kalshi_p": order["kalshi_p"],
             "pm_p": round((m[1] if order["side"] == "up" else 1 - m[1]), 4) if m else None,
             "k_up0": round(k_up, 4), "state": "watching", "filled": 0.0}
        self.rows.append(r)
        self._watch[r["id"]] = (r, [])
        row["sim"] = {"client_id": r["id"], "state": "watching", "side": r["side"], "limit": r["limit"]}
        save(self.rows, self.path)                       # so a restart records it (as "no data") instead of losing it

    def observe(self, snap, now=None):
        if not self._watch:
            return
        try:
            self._observe(snap, time.time() if now is None else now)
        except Exception as e:                         # a record only: never let it stop the recorder
            if not getattr(self, "_warned", False):
                self._warned = True
                self.out(f"simulated order check failed: {type(e).__name__}: {str(e)[:120]}")

    def _observe(self, snap, now):
        L = self.L
        for r, trace in list(self._watch.values()):
            if r["tk"] != snap["tk"]:
                continue
            ds = now - r["t_signal"]
            lv = side_levels(snap["pm"], r["side"])
            avail = round(sum(q for p, q in lv if p <= r["limit"] + 1e-9), 2)
            m = mids(snap)
            state = [lv[0][0] if lv else None, avail, round(m[0], 4) if m else None]
            if len(trace) < 200 and (not trace or trace[-1][1:] != state):
                trace.append([round(ds, 3)] + state)
            if r["state"] == "watching":
                if avail < r["count"] - 1e-9:
                    r.update(state="not filled", gone_s=round(ds, 3))
                    self._decided(r)
                elif ds >= L["decide_s"] - 1e-9:
                    q, c = walk(lv, r["limit"], qty=r["count"])
                    bq, bc = walk(lv, r["limit"], dollars=L["big_stake"], rate=L["fee"])
                    r.update(state="filled", filled=q, avg_price=round(c / q, 4), decided_s=round(ds, 3),
                             fee=cents_up(q * fee(c / q, L["fee"])), big={"shares": bq, "cost": bc, "avail": avail})
                    self._decided(r)
            if ds > L["watch_s"]:
                self._end(r, trace)

    def _end(self, r, trace):
        del self._watch[r["id"]]
        if r["state"] == "watching":                    # no book reached us in time
            r.update(state="no data")
            self._decided(r)
        try:
            os.makedirs(os.path.dirname(self.traces), exist_ok=True)
            with open(self.traces, "a") as f:
                f.write(json.dumps({"id": r["id"], "trace": trace}, separators=(",", ":")) + "\n")
        except OSError as e:
            self.out(f"could not save a simulated order's trace: {e}")

    def _decided(self, r):
        self._done.append((r["id"], {"state": r["state"], "filled": r["filled"], "avg_price": r.get("avg_price")}))
        save(self.rows, self.path)
        self.out(f"{time.strftime('%H:%M:%S')} sim order {r['coin'].upper()} {r['side']} at {r['limit']:.2f} "
                 f"(Kalshi {100 * r['kalshi_p']:.1f}%, {r['left_s']} s left): "
                 + (f"FILLED {r['filled']} at {r['avg_price']:.2f}" if r["state"] == "filled" else
                    f"not filled (no shares at our limit {r['gone_s']:.2f} s after the gap)" if r["state"] == "not filled"
                    else r["state"]))

    def poll(self, now=None):
        now = time.time() if now is None else now
        for r, trace in list(self._watch.values()):     # a market whose books stopped coming: end its watch anyway
            if now - r["t_signal"] > self.L["watch_s"] + 5:
                self._end(r, trace)
        out, self._done = self._done, []
        return out

    def settle(self, rows):
        """Settle filled tries whose window's paper trade has settled (that trade's result is Kalshi's)."""
        res = {r["tk"]: r["status"] == "won" for r in rows if r["status"] in ("won", "lost")}
        side = {r["tk"]: r["side"] for r in rows}
        changed = False
        for r in self.rows:
            if r["state"] != "filled" or "won" in r or r["tk"] not in res:
                continue
            won = res[r["tk"]] == (r["side"] == side[r["tk"]])
            cost = round(r["filled"] * r["avg_price"] + r["fee"], 4)
            r.update(won=won, cost=cost, payout=r["filled"] if won else 0.0,
                     pnl=round((r["filled"] if won else 0.0) - cost, 4))
            b = r.get("big")
            if b and b["shares"]:
                bcost = round(b["cost"] + cents_up(b["shares"] * fee(b["cost"] / b["shares"], self.L["fee"])), 4)
                b.update(cost_fee=bcost, pnl=round((b["shares"] if won else 0.0) - bcost, 4))
            changed = True
        if changed:
            save(self.rows, self.path)
        return changed


def summary(rows=None):
    """Tries, fills and settled results: in all, by coin and by Kalshi's chance for the side bought. `worth` values
    each fill at Kalshi's chance at the gap (shares x chance - cost): far less noisy than the results."""
    rows = load() if rows is None else rows
    tries = [r for r in rows if r["state"] in ("filled", "not filled")]

    def block(rs):
        f = [r for r in rs if r["state"] == "filled"]
        s = [r for r in f if "won" in r]
        cost, pnl = sum(r["cost"] for r in s), sum(r["pnl"] for r in s)
        big = [r["big"] for r in s if r.get("big", {}).get("pnl") is not None]
        bc, bp = sum(b["cost_fee"] for b in big), sum(b["pnl"] for b in big)
        worth = sum(r["filled"] * r["kalshi_p"] - r["cost"] for r in s)
        return {"tries": len(rs), "filled": len(f), "fill_rate": round(len(f) / len(rs), 4) if rs else None,
                "settled": len(s), "won": sum(r["won"] for r in s), "exp_won": round(sum(r["kalshi_p"] for r in s), 2),
                "pm_exp_won": round(sum(r["pm_p"] for r in s if r.get("pm_p") is not None), 2),
                "cost": round(cost, 4), "pnl": round(pnl, 4), "roi": round(pnl / cost, 4) if cost else None,
                "worth_roi": round(worth / cost, 4) if cost else None,
                "big_n": len(big), "big_cost": round(bc, 2), "big_pnl": round(bp, 2),
                "big_roi": round(bp / bc, 4) if bc else None}

    band = lambda r: "under 45%" if r["kalshi_p"] < 0.45 else "45-70%" if r["kalshi_p"] < 0.70 else "70% and up"
    return {"all": block(tries), "by_coin": {c: block([r for r in tries if r["coin"] == c]) for c in C.CROSS_FAST["coins"]},
            "by_chance": {b: block([r for r in tries if band(r) == b]) for b in ("under 45%", "45-70%", "70% and up")},
            "since": min((r["t_signal"] for r in rows), default=None), "decide_s": cfg()["decide_s"]}


def report(s=None):
    s = s or summary()
    since = (dt.datetime.fromtimestamp(s["since"]).strftime("%Y-%m-%d %H:%M") if s["since"] else "-")
    lines = [f"simulated orders since {since} (the real test's rule, $0.20; fills judged {s['decide_s']} s after the gap,"
             " calibrated on the 215 real orders, errs toward filling)",
             "              tries  filled  rate | settled  won  Kalshi-exp  PM-exp |  $0.20 bets: pnl   return  "
             "worth at Kalshi | $10 at the same limit: pnl  return"]
    def row(name, b):
        r = lambda x: "    -  " if x is None else f"{100 * x:+6.1f}%"
        rate = "  -  " if b["fill_rate"] is None else f"{100 * b['fill_rate']:4.1f}%"
        return (f"  {name:11} {b['tries']:5}  {b['filled']:6}  {rate} | {b['settled']:7}  {b['won']:3}  {b['exp_won']:10.1f}  "
                f"{b['pm_exp_won']:6.1f} |        ${b['pnl']:+6.2f}  {r(b['roi'])}  {r(b['worth_roi'])}       |"
                f"        ${b['big_pnl']:+7.2f}  {r(b['big_roi'])}")
    lines.append(row("all", s["all"]))
    lines += [row(c.upper(), b) for c, b in s["by_coin"].items() if b["tries"]]
    lines += [row(k, b) for k, b in s["by_chance"].items() if b["tries"]]
    lines.append("  ('worth at Kalshi' = each fill valued at Kalshi's chance at the gap instead of its result: the steadier"
                 " measure; '$10' = what the feed showed at our limit, more than the real engine would have had)")
    return "\n".join(lines)
