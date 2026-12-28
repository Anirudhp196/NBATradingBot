"""Step 4: copy the chosen wallets' trades from T0 to T1 on paper and value the copies (no look-ahead in the choice;
the follow uses only each wallet's public fills and the markets' public trade prints).

Copy rule, per followed wallet and outcome token:
- The wallet's first BUY of a token (fill of $20+) opens a copy: $10 bought `delay` seconds later (30 s and 300 s),
  at the first public print at or after that moment that shows the token's ASK: a taker BUY of the token, or a taker
  SELL of the other outcome of the same market (bid of the other side = 1 - our ask). Later buys of the same token
  while the copy is open add nothing.
- The copy is closed when the wallet has sold half or more of the shares it bought since the copy opened, or merged
  the market's two sides (MERGE) or converted it (CONVERSION): we sell `delay` seconds after that, at the first print
  showing the token's BID (taker SELL of the token, or taker BUY of the other outcome). Otherwise it is held to
  settlement (token payout from /v2/tokens), or, if unresolved on 2026-12-25 18:00 UTC, marked at that time's price.
- Fee: Polymarket's taker fee shares x rate x p x (1 - p) on both our buy and our sell, rate from the market's
  feeSchedule (0 where fees are off); redemption is free.
- No print within 6 h of the moment we would act: that copy is not made ("no fill") or, for an exit, held on.
- delay 0 ("leader's price"): the wallet's own fill price on the way in and out, no fee: the result of the same
  positions without any delay, to show what the delay costs.

Output copies.json (one row per copy) and follow_meta.json.
"""
import bisect
import collections
import concurrent.futures as cf
import json
import random
import sys
import urllib.parse

from cfg import DATA, DELAYS, GAMMA, K, STAKE, T0, T1, VALUE_AT, load, pages, save

MIN_LEADER_USDC = 20.0
MAX_WAIT = 6 * 3600
MAX_ACT_PAGES = 40          # 40,000 activity rows a wallet; beyond that the wallet is truncated (flagged)
MAX_FEED_PAGES = 60         # 60,000 taker prints a market
MAX_COPIES = 150            # per wallet; a random sample beyond that (weight recorded)


def activity(w):
    url = (f"{DATA}/v2/activity?user={w}&start={T0}&end={VALUE_AT}&sort_direction=ASC&limit=1000"
           f"&type=TRADE,MERGE,CONVERSION")
    rows, n, last = [], 0, None
    cur = None
    while True:
        d = K.get(url + (f"&cursor={urllib.parse.quote(cur)}" if cur else ""))
        rows += d.get("data") or []
        n += 1
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur:
            break
        if n >= MAX_ACT_PAGES:
            last = rows[-1]["timestamp"]
            break
    return rows, last


def episodes(rows, truncated_at):
    """Copy signals from one wallet's rows (ascending)."""
    open_ = {}
    out = []
    for r in rows:
        t = r["timestamp"]
        typ = r.get("type")
        tok = r.get("token_id")
        cond = r.get("condition_id")
        if typ == "TRADE" and r.get("side") == "BUY":
            if tok in open_:
                open_[tok]["bought"] += r["size"]
                continue
            if t >= T1 or (r.get("usdc_size") or 0) < MIN_LEADER_USDC or not (0 < r["price"] < 1):
                continue
            e = {"token": tok, "cond": cond, "t": t, "lpx": r["price"], "lusdc": r["usdc_size"], "bought": r["size"],
                 "sold": 0.0, "exit_t": None, "exit_lpx": None, "exit_why": None, "slug": r.get("slug"),
                 "event": r.get("event_slug"), "title": r.get("title"), "outcome": r.get("outcome")}
            open_[tok] = e
            out.append(e)
        elif typ == "TRADE" and r.get("side") == "SELL":
            e = open_.get(tok)
            if not e:
                continue
            e["sold"] += r["size"]
            if e["sold"] >= 0.5 * e["bought"]:
                e["exit_t"], e["exit_lpx"], e["exit_why"] = t, r["price"], "sold"
                del open_[tok]
        elif typ in ("MERGE", "CONVERSION"):
            for k in [k for k, e in open_.items() if e["cond"] == cond]:
                e = open_.pop(k)
                e["exit_t"], e["exit_why"] = t, typ.lower()
    for e in out:
        e["truncated"] = bool(truncated_at and e["exit_t"] is None)
    return out


class Feed:
    """Taker prints of one market, ascending, from the earliest time needed (or as far back as the cap reaches)."""

    def __init__(self, cond, since):
        rows, reached = [], False
        for r in pages(f"{DATA}/v2/trades?condition={cond}&limit=1000", max_pages=MAX_FEED_PAGES):
            rows.append((r["timestamp"], r["token_id"], r["side"], r["price"]))
            if r["timestamp"] < since - 60:
                reached = True
                break
        else:
            reached = len(rows) < 1000 * MAX_FEED_PAGES
        rows.sort(key=lambda x: x[0])
        self.rows = rows
        self.ts = [x[0] for x in rows]
        self.reached = reached

    def first(self, tok, t, want):
        """(price, time) of the first print at or after t that shows tok's ask (want='ask') or bid."""
        i = bisect.bisect_left(self.ts, t)
        for ts, tk, side, px in self.rows[i:]:
            if ts > t + MAX_WAIT:
                return None
            if not (0 < px < 1):
                continue
            if want == "ask":
                if tk == tok and side == "BUY":
                    return px, ts
                if tk != tok and side == "SELL":
                    return 1 - px, ts
            else:
                if tk == tok and side == "SELL":
                    return px, ts
                if tk != tok and side == "BUY":
                    return 1 - px, ts
        return None


def fee_rates(conds):
    out = {}
    conds = list(conds)
    for closed in ("true", "false"):
        todo = [c for c in conds if c not in out]
        for i in range(0, len(todo), 20):
            q = "&".join(f"condition_ids={c}" for c in todo[i:i + 20])
            try:
                d = K.get(f"{GAMMA}/markets?{q}&closed={closed}&limit=50")
            except Exception as e:
                print("gamma fail", e, file=sys.stderr)
                continue
            for m in d:
                fs = m.get("feeSchedule") or {}
                out[m["conditionId"]] = {"rate": float(fs.get("rate") or 0) if m.get("feesEnabled") else 0.0,
                                         "tags": [t.get("slug") for t in ((m.get("events") or [{}])[0].get("tags") or [])],
                                         "category": (m.get("events") or [{}])[0].get("category") or m.get("category"),
                                         "sports_type": m.get("sportsMarketType"), "neg_risk": m.get("negRisk"),
                                         "line": m.get("line"), "question": m.get("question"),
                                         "git": m.get("groupItemTitle"),
                                         "event_slug": (m.get("events") or [{}])[0].get("slug"),
                                         "event_title": (m.get("events") or [{}])[0].get("title")}
    return out


def payouts(tokens):
    out = {}
    tokens = list(tokens)
    for i in range(0, len(tokens), 50):
        d = K.get(f"{DATA}/v2/tokens?token_id={','.join(tokens[i:i + 50])}", ttl=6 * 3600)
        for r in d.get("data") or []:
            out[r["token_id"]] = r
    return out


def mark(tok):
    try:
        d = K.get(f"{DATA}/v2/prices-history?token_id={tok}&as_of={VALUE_AT}")
        pts = d.get("data") or []
        return pts[-1]["price"] if pts else None
    except Exception:
        return None


def fee(shares, px, rate):
    return shares * rate * px * (1 - px)


def price_cond(cond, t0, es, rates, pay):
    try:
        feed = Feed(cond, t0)
    except Exception as ex:
        print("feed fail", cond, ex, file=sys.stderr)
        feed = None
    rate = (rates.get(cond) or {}).get("rate", 0.0)
    out = []
    for e in es:
        p = pay.get(e["token"]) or {}
        final = p.get("final_price") if p.get("resolved") else None
        row = dict(e, rate=rate, final=final, resolved=final is not None, feed_ok=bool(feed and feed.reached),
                   info=rates.get(cond))
        if final is None:
            row["mark"] = mark(e["token"])
        end_val = final if final is not None else row.get("mark")
        # delay 0: the leader's own prices, no fee
        xp = None
        if e["exit_t"]:
            xp = e["exit_lpx"]
            if xp is None and feed:                     # merged or converted: the bid at that moment
                g0 = feed.first(e["token"], e["exit_t"], "bid")
                xp = g0[0] if g0 else None
        if xp is None:
            xp = end_val
        if xp is not None:
            sh = STAKE / e["lpx"]
            row["d0"] = {"buy": e["lpx"], "sell": xp, "pnl": sh * xp - STAKE}
        for d in DELAYS:
            r = {"buy": None, "skip": "no print within 6 h" if feed else "no feed"}
            if feed:
                got = feed.first(e["token"], e["t"] + d, "ask")
                if got and e["exit_t"] and got[1] >= e["exit_t"] + d:
                    r = {"buy": None, "skip": "leader out before our buy"}
                elif got:
                    buy, bt = got
                    sh = STAKE / buy
                    cost = STAKE + fee(sh, buy, rate)
                    sell, how = None, None
                    if e["exit_t"]:
                        g2 = feed.first(e["token"], max(e["exit_t"] + d, bt + 1), "bid")
                        if g2:
                            sell, how = g2[0], "sold"
                    if sell is not None:
                        val = sh * sell - fee(sh, sell, rate)
                    elif end_val is not None:
                        val, how = sh * end_val, ("settled" if final is not None else "marked")
                    else:
                        val = None
                    r = {"buy": buy, "buy_wait": bt - e["t"], "sell": sell, "how": how, "cost": cost, "value": val,
                         "pnl": None if val is None else val - cost}
            row[f"d{d}"] = r
        out.append(row)
    return out


def main():
    leaders = load("leaders.json")
    who = {}
    for g, ws in leaders["groups"].items():
        for w in ws:
            who.setdefault(w, []).append(g)
    print("wallets", len(who), file=sys.stderr)
    eps, meta = [], {"wallets": {}}
    rnd = random.Random(11)
    with cf.ThreadPoolExecutor(3) as ex:
        acts = dict(zip(who, ex.map(lambda w: _safe(activity, w), who)))
    for i, w in enumerate(who):
        if isinstance(acts[w], Exception):
            print("activity fail", w, acts[w], file=sys.stderr)
            meta["wallets"][w] = {"groups": who[w], "error": str(acts[w])}
            continue
        rows, trunc = acts[w]
        es = episodes(rows, trunc)
        n_all = len(es)
        if n_all > MAX_COPIES:
            es = sorted(rnd.sample(es, MAX_COPIES), key=lambda e: e["t"])
        for e in es:
            e["wallet"] = w
            e["weight"] = n_all / len(es)
        eps += es
        meta["wallets"][w] = {"groups": who[w], "rows": len(rows), "truncated_at": trunc, "episodes": n_all,
                              "sampled": len(es), "buys": sum(1 for r in rows if r.get("type") == "TRADE" and r.get("side") == "BUY")}
        print(i, w, len(rows), n_all, file=sys.stderr)
    del acts
    save("episodes.json", eps)
    save("follow_meta.json", meta)
    since = collections.defaultdict(lambda: 1e12)
    by_cond = collections.defaultdict(list)
    for e in eps:
        since[e["cond"]] = min(since[e["cond"]], e["t"])
        by_cond[e["cond"]].append(e)
    print("episodes", len(eps), "markets", len(since), file=sys.stderr)
    rates = fee_rates(since)
    pay = payouts({e["token"] for e in eps})
    out = []
    items = sorted(since.items(), key=lambda x: x[1])
    with cf.ThreadPoolExecutor(4) as ex:
        futs = [ex.submit(price_cond, c, t0, by_cond[c], rates, pay) for c, t0 in items]
        for j, f in enumerate(cf.as_completed(futs)):
            try:
                out += f.result()
            except Exception as e2:
                print("price fail", e2, file=sys.stderr)
            if j % 200 == 0:
                print("market", j, len(items), file=sys.stderr)
                save("copies.json", out)
    save("copies.json", out)
    print("copies", len(out))


def _safe(f, *a):
    try:
        return f(*a)
    except Exception as e:
        return e


if __name__ == "__main__":
    main()
