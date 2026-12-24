"""Real-money orders for the crypto follow test (owner's request 2026-12-24), built switched off.

At each paper signal the recorder calls `act`. It always works out the order a live bot would send
(`plan`: buy on Polymarket US the side Kalshi favours, immediate-or-cancel, at most max_slip above the
best offer seen and with price + API fee at least min_edge under Kalshi's chance for that side) and saves
it on the paper trade as "plan", so the order logic can be compared with paper before money is used.
It sends the order only when the loop holds a broker, which `connect` returns only when every switch is
on (`problems()` is empty): config.LIVE_ENABLED, config.POLYMARKET_US_APPROVED and CROSS_LIVE["enabled"]
all True, the loop started with --live, Polymarket US keys loading from ~/.prop-edge/, a balance read
that works, and no kill file. Then `limits` checks per-window, per-day and open-position caps first.

Every order sent is journaled in data/crypto/live.jsonl (append-only; never edit it by hand). Its client
id comes from the window and side and is sent as Polymarket's Idempotency-Key, and the window's paper
trade is saved before the send, so a restart cannot send the same window twice. P&L uses Kalshi's result
(same rule) and an estimated fee; Polymarket's own statements are the record of what was charged.
"""
import datetime as dt
import os
import urllib.request
from zoneinfo import ZoneInfo

from . import config as C
from .net import DATA, _CTX
from .trade import risk
from .trade.journal import ACTIVE, Journal
from .trade.model import Order, Result, client_id

DIR = os.path.join(DATA, "crypto")
ET = ZoneInfo("America/New_York")


def journal():
    return Journal("crypto-live", path=os.path.join(DIR, "live.jsonl"))


def kill_path():
    return os.path.join(DIR, "KILL")


def killed():
    return os.path.exists(kill_path()) or risk.killed()


def fee(p, rate):
    return rate * p * (1 - p)


def et_day(ts):
    return dt.datetime.fromtimestamp(ts, ET).strftime("%Y-%m-%d")


# ---------- what to send ----------
def plan(snap, side, cfg=None):
    """The order a live bot would send at this snapshot: {side, limit, count, ...} or {"skip": reason}."""
    from .crossfollow import mids, side_levels
    L = cfg or C.CROSS_LIVE
    m = mids(snap)
    lv = side_levels(snap["pm"], side)
    if not m or not lv:
        return {"skip": "no two-sided book"}
    best = lv[0][0]
    kp = m[0] if side == "up" else 1 - m[0]
    # highest whole-cent price whose price + fee still leaves min_edge under Kalshi's chance
    cap = max((c / 100 for c in range(1, 100) if c / 100 + fee(c / 100, L["fee"]) <= kp - L["min_edge"] + 1e-9), default=0.0)
    limit = round(min(best + L["max_slip"], cap), 2)
    out = {"side": side, "best": best, "kalshi_p": round(kp, 4), "limit": limit}
    if limit < best - 1e-9:
        return dict(out, skip=f"best offer {best:.2f} is above the {limit:.2f} cap")
    count = int(L["stake"] // (limit + fee(limit, L["fee"])))
    if count < 1:
        return dict(out, skip="stake buys less than one share")
    return dict(out, count=count, est_fee=round(count * fee(limit, L["fee"]), 2),
                est_cost=round(count * (limit + fee(limit, L["fee"])), 2))


def _committed(s, rate):
    """Dollars an order put at risk: what filled, or everything it asked for while its state is unknown."""
    o = s["order"]
    if s["status"] in ACTIVE:
        return o["count"] * (o["price"] + fee(o["price"], rate))
    px = s["avg_price"] or o["price"]
    return s["filled"] * (px + fee(px, rate))


def limits(p, window_close, now, cfg=None):
    """None if an order for plan `p` fits every cap, else the reason it does not."""
    L = cfg or C.CROSS_LIVE
    orders = journal().orders().values()
    day = et_day(now)
    today = [s for s in orders if s["day"] == day]
    if len(today) >= L["max_orders_per_day"]:
        return f"{len(today)} orders today (cap {L['max_orders_per_day']})"
    if sum(s["order"]["start"] == window_close for s in orders) >= L["max_per_window"]:
        return f"{L['max_per_window']} orders already in this window"
    spent = sum(_committed(s, L["fee"]) for s in today)
    if spent + p["est_cost"] > L["max_day_cost"] + 1e-9:
        return f"${spent:.2f} sent today (cap ${L['max_day_cost']:.0f})"
    pnl = sum(s["settle"]["pnl"] for s in today if "settle" in s)
    if pnl <= -L["max_day_loss"] + 1e-9:
        return f"down ${-pnl:.2f} today (stop at ${L['max_day_loss']:.0f})"
    held = sum(_committed(s, L["fee"]) for s in orders if "settle" not in s)
    if held + p["est_cost"] > L["max_open_cost"] + 1e-9:
        return f"${held:.2f} in open positions (cap ${L['max_open_cost']:.0f})"
    return None


# ---------- switches and the broker ----------
def problems(live_flag):
    """Everything standing between this loop and a real order; empty means armed (keys checked in connect)."""
    out = []
    if not live_flag:
        out.append("started without --live")
    if not C.LIVE_ENABLED:
        out.append("config.LIVE_ENABLED is False")
    if not C.POLYMARKET_US_APPROVED:
        out.append("config.POLYMARKET_US_APPROVED is False")
    if not C.CROSS_LIVE["enabled"]:
        out.append('config.CROSS_LIVE["enabled"] is False')
    if killed():
        out.append("a kill file exists (data/crypto/KILL or data/trade/KILL)")
    return out


def _transport(req):
    with urllib.request.urlopen(req, timeout=C.CROSS_LIVE["timeout_s"], context=_CTX) as r:
        return r.status, r.read()


def broker():
    """Polymarket US broker from the keys in ~/.prop-edge/ (raises auth.CredentialError if missing)."""
    from .trade import auth
    from .trade.polymarket_us import PolymarketUSBroker
    return PolymarketUSBroker(C.POLYMARKET_US_API, auth.load("polymarket_us", "prod"), transport=_transport)


def connect(live_flag, out=print):
    """A broker if every switch is on and the keys work (one balance read), else None. Never raises."""
    why = problems(live_flag)
    if why:
        out("live orders off: " + "; ".join(why))
        return None
    try:
        b = broker()
        out(f"live orders ON: Polymarket US balance ${b.balance():.2f}")
        return b
    except Exception as e:
        out(f"live orders off: could not use the Polymarket US keys ({type(e).__name__}: {str(e)[:160]})")
        return None


# ---------- at a signal, and after ----------
def act(row, snap, brk=None, now=None, out=print):
    """Save the plan on the paper trade; send it if a broker is given and the caps allow."""
    import time
    now = now or time.time()
    p = row["plan"] = plan(snap, row["side"])
    if "skip" in p or brk is None:
        return None
    close = dt.datetime.fromtimestamp(row["close"], dt.timezone.utc).isoformat()
    why = limits(p, close, now)
    if why or killed():
        p["blocked"] = why or "kill file"
        out(f"live order held back for {row['tk']}: {p['blocked']}")
        return None
    day = et_day(now)
    leg = f"{row['tk']}:{row['side']}"
    o = Order(venue="polymarket_us", market=row["slug"], side="yes" if row["side"] == "up" else "no",
              price=p["limit"], count=p["count"], intent="take", client_id=client_id(day, leg, "take"), leg_id=leg,
              label=f"{row.get('coin', 'btc').upper()} {row['side']} {row['tk']}", start=close,
              fair=p["kalshi_p"], est_fee=p["est_fee"])
    J = journal()
    if o.client_id in J.orders():
        return None                                  # sent before a restart; never twice
    try:
        res = brk.place(o)
    except Exception as e:                           # reply lost: reconcile looks it up by market
        res = Result("error", message=f"{type(e).__name__}: {str(e)[:200]}")
    J.placed(day, o, res)
    row["live"] = {"client_id": o.client_id, "status": res.status, "filled": res.filled, "avg_price": res.avg_price,
                   "limit": o.price, "count": o.count, "venue_order_id": res.venue_order_id}
    out(f"live order {row['tk']} {row['side']}: {res.status}, {res.filled}/{o.count} at {res.avg_price or o.price:.2f}"
        + (f" ({res.message[:120]})" if res.message else ""))
    return res


def reconcile(brk, rows):
    """Look up orders whose state is unknown (a lost reply) and record what happened."""
    J = journal()
    by_cid = {r["live"]["client_id"]: r for r in rows if r.get("live")}
    for cid, s in J.active().items():
        o = s["order"]
        res = brk.order_status(s["venue_order_id"]) if s["venue_order_id"] else brk.find(cid, o["market"])
        if res is None:
            res = Result("rejected", message="venue has no record of it")
        J.updated(cid, res, reason="reconcile")
        if cid in by_cid:
            by_cid[cid]["live"].update(status=res.status, filled=res.filled, avg_price=res.avg_price or o["price"])


def settle_live(rows):
    """Journal the result of each filled live order whose paper trade has settled. Returns True if any."""
    J = journal()
    done = J.orders()
    changed = False
    for r in rows:
        lv = r.get("live")
        if not lv or r["status"] not in ("won", "lost") or "pnl" in lv:
            continue
        s = done.get(lv["client_id"])
        if s is None or s["status"] in ACTIVE:
            continue
        px = s["avg_price"] or s["order"]["price"]
        cost = s["filled"] * (px + fee(px, C.CROSS_LIVE["fee"]))
        payout = float(s["filled"]) if r["status"] == "won" else 0.0
        if "settle" not in s and s["filled"]:
            J.settled(lv["client_id"], "yes" if r["status"] == "won" else "no", cost, payout)
        lv.update(filled=s["filled"], avg_price=px, pnl=round(payout - cost, 2))
        changed = True
    return changed


def summary():
    orders = list(journal().orders().values())
    filled = [s for s in orders if s["filled"]]
    settled = [s for s in orders if "settle" in s]
    return {"orders": len(orders), "filled": len(filled), "settled": len(settled),
            "won": sum(s["settle"]["payout"] > 0 for s in settled),
            "cost": round(sum(s["settle"]["cost"] for s in settled), 2),
            "pnl": round(sum(s["settle"]["pnl"] for s in settled), 2)}
