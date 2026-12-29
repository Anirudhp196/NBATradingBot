"""Step 4, per period: profile each leader from data before T0, turn its fills in [T0, T1) into copy signals, flag the
"best trades" filters (fixed 2026-12-28 before any result was seen), sample, and price every copy from public prints.

Copy rule (as ../follow.py): a leader's first BUY of a token ($20+ fill) opens a $10 copy at the first public print at
or after fill + delay that shows the token's ask (a taker BUY of the token, or a taker SELL of the other outcome);
closed when the leader has sold half of what it bought since, or merged/converted the market (we sell at the first
print showing the bid, delay later); otherwise held to settlement, or marked at VALUE_AT if unresolved. Taker fee at the
market's own rate on our buy and sell. "d0" = the leader's own prices, no fee.

Filters (each from information available when the leader traded):
  a conviction: the buy's USDC >= the leader's own 75th percentile of $20+ buys in the 30 days before T0 (20+ buys)
  b consensus:  a 2nd different wallet of the group made its first buy of the same token within 24 h after another
                group wallet's; copied at the 2nd buy; closed at the first exit of either wallet after that
  c specialist: the trade's category is the one where the leader made the most realized profit on positions closed
                in the 30 days before T0, and that profit was > 0
  d price band: the leader's price 0.20-0.85
  e directional: the leader is not market-maker-like (<= 3,000 fills in the 30 days before T0, and bought both outcomes
                of the same market in <= 20% of the markets it bought then)
  f US-tradable: the market is listed on Polymarket US (us_t0.py), US fee instead (analysis only)

Sampling: per leader, up to SAMPLE_A signals from stratum A (a, or c and d) and SAMPLE_B from the rest, each copy
weighted by its stratum's signals / copies priced; consensus signals up to SAMPLE_CONS per group, weighted the same way.

Usage: python3 research/sweep/copy_traders/picks/follow_t0.py PERIOD [--profile-only]
Output: data/picks/profile_{PERIOD}.json, signals_{PERIOD}.json, copies_{PERIOD}.json
"""
import bisect
import collections
import concurrent.futures as cf
import random
import sys
import urllib.parse

from cfgp import (CONSENSUS_S, CONVICTION_MIN_BUYS, CONVICTION_Q, DATA, DELAYS, K, MM_BOTH, MM_FILLS, PERIODS,
                  PRICE_BAND, SAMPLE_A, SAMPLE_B, SAMPLE_CONS, SEL_DAYS, STAKE, VALUE_AT, hpath, load, rpath, save)
import follow as F                  # Feed, fee_rates, payouts (read-only use of the earlier study's code)
import usmatch

MIN_LEADER_USDC = 20.0
MAX_ACT_PAGES = 40
PRE_PAGES = 10                      # pre-T0 buys: the latest 10,000 trade rows before T0
POS_PAGES = 4                       # pre-T0 closed positions: the latest 2,000

LEAGUE = {"nba": "NBA", "nfl": "NFL", "nhl": "NHL", "cfb": "college football", "cbb": "college basketball",
          "mlb": "MLB", "atp": "tennis", "wta": "tennis", "cs2": "esports", "lol": "esports", "dota2": "esports",
          "val": "esports"}


def category(event_slug, slug=None):
    """From the slugs alone, so the same rule serves positions closed before T0 and trades after it."""
    s = (event_slug or slug or "").lower()
    if "updown" in s or "up-or-down" in s:
        return "crypto up/down"
    if usmatch.SPORT.match(s):
        return "sports: " + LEAGUE.get(s.split("-")[0], "soccer and other")
    if any(k in s for k in ("bitcoin", "btc", "ethereum", "solana", "xrp", "crypto")):
        return "crypto, other"
    return "other"


def _pages(url, max_pages):
    rows, cur, n, trunc = [], None, 0, False
    while True:
        d = K.get(url + (f"&cursor={urllib.parse.quote(cur)}" if cur else ""))
        rows += d.get("data") or []
        n += 1
        cur = (d.get("pagination") or {}).get("next_cursor")
        if not cur:
            break
        if n >= max_pages:
            trunc = True
            break
    return rows, trunc


def profile(w, t0, rank):
    a = t0 - SEL_DAYS * 86400
    rows, trunc = _pages(f"{DATA}/v2/activity?user={w}&start={a}&end={t0 - 1}&sort_direction=DESC&limit=1000&type=TRADE",
                         PRE_PAGES)
    buys = [r for r in rows if r.get("side") == "BUY"]
    sizes = sorted(r.get("usdc_size") or 0 for r in buys if (r.get("usdc_size") or 0) >= MIN_LEADER_USDC)
    q = sizes[int(CONVICTION_Q * (len(sizes) - 1))] if len(sizes) >= CONVICTION_MIN_BUYS else None
    toks = collections.defaultdict(set)
    for r in buys:
        toks[r.get("condition_id")].add(r.get("token_id"))
    both = sum(1 for v in toks.values() if len(v) > 1) / len(toks) if toks else None
    pos, ptrunc = _pages(f"{DATA}/v2/positions?user={w}&status=CLOSED&start={a}&end={t0 - 1}&limit=500&sort_by=TIMESTAMP",
                         POS_PAGES)
    cat = collections.defaultdict(float)
    for p in pos:
        if a <= (p.get("last_event_at") or 0) < t0:
            cat[category(p.get("event_slug"), p.get("slug"))] += p.get("realized_pnl") or 0
    top = max(cat, key=lambda k: cat[k]) if cat else None
    fills = (rank.get(w) or {}).get("n_sel") or 0
    return {"wallet": w, "pre_rows": len(rows), "pre_truncated": trunc, "pre_buys": len(sizes), "conviction_usdc": q,
            "both_share": both, "markets_bought": len(toks), "fills_30d": fills, "closed": len(pos),
            "closed_truncated": ptrunc, "cat_pnl": dict(cat), "top_cat": top if top and cat[top] > 0 else None,
            "mm_like": bool(fills > MM_FILLS or (both is not None and both > MM_BOTH))}


def activity(w, t0):
    return _pages(f"{DATA}/v2/activity?user={w}&start={t0}&end={VALUE_AT}&sort_direction=ASC&limit=1000"
                  f"&type=TRADE,MERGE,CONVERSION", MAX_ACT_PAGES)


def episodes(rows, t1, truncated):
    """../follow.py episodes() with the period's T1."""
    open_, out = {}, []
    for r in rows:
        t, typ, tok, cond = r["timestamp"], r.get("type"), r.get("token_id"), r.get("condition_id")
        if typ == "TRADE" and r.get("side") == "BUY":
            if tok in open_:
                open_[tok]["bought"] += r["size"]
                continue
            if t >= t1 or (r.get("usdc_size") or 0) < MIN_LEADER_USDC or not (0 < r["price"] < 1):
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
        e["truncated"] = bool(truncated and e["exit_t"] is None)
    return out


def consensus(eps_by_wallet, wallets):
    """First moment a 2nd different wallet of the group opened the same token within 24 h after another's opening."""
    by_tok = collections.defaultdict(list)
    for w in wallets:
        for e in eps_by_wallet.get(w, []):
            by_tok[e["token"]].append((e["t"], w, e))
    out = []
    for tok, xs in by_tok.items():
        xs.sort(key=lambda x: x[0])
        for i, (t2, w2, e2) in enumerate(xs):
            first = next(((t1, w1, e1) for t1, w1, e1 in xs[:i] if w1 != w2 and t2 - t1 <= CONSENSUS_S), None)
            if not first:
                continue
            t1, w1, e1 = first
            exits = [(e["exit_t"], e) for e in (e1, e2) if e["exit_t"] and e["exit_t"] >= t2]
            ex = min(exits, key=lambda x: x[0])[1] if exits else None
            c = {k: e2[k] for k in ("token", "cond", "t", "lpx", "lusdc", "slug", "event", "title", "outcome")}
            c.update(exit_t=ex["exit_t"] if ex else None, exit_lpx=ex["exit_lpx"] if ex else None,
                     exit_why=ex["exit_why"] if ex else None, wallet=w2, first_wallet=w1, first_t=t1,
                     truncated=bool(e1.get("truncated") or e2.get("truncated")))
            out.append(c)
            break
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


def price_cond(cond, since, es, rates, pay):
    """../follow.py price_cond() with this study's delays and valuation time."""
    try:
        feed = F.Feed(cond, since)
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
        xp = None
        if e["exit_t"]:
            xp = e["exit_lpx"]
            if xp is None and feed:
                g0 = feed.first(e["token"], e["exit_t"], "bid")
                xp = g0[0] if g0 else None
        if xp is None:
            xp = end_val
        if xp is not None:
            row["d0"] = {"buy": e["lpx"], "sell": xp, "pnl": STAKE / e["lpx"] * xp - STAKE, "cost": STAKE,
                         "how": "sold" if e["exit_t"] and e["exit_lpx"] is not None else ("settled" if final is not None else "marked")}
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
                    r = {"buy": buy, "buy_t": bt, "buy_wait": bt - e["t"], "sell": sell, "how": how, "cost": cost,
                         "value": val, "pnl": None if val is None else val - cost}
            row[f"d{d}"] = r
        out.append(row)
    return out


def main():
    label = sys.argv[1]
    _, t0, t1 = next(p for p in PERIODS if p[0] == label)
    L = load(hpath("leaders.json"))[label]
    rank = load(rpath(f"ranks_{label}.json"))
    wallets = list(dict.fromkeys(L["monthly"] + L["alltime"]))
    # 1. profiles (before T0)
    prof = load(rpath(f"profile_{label}.json"), {})
    todo = [w for w in wallets if w not in prof]
    with cf.ThreadPoolExecutor(3) as ex:
        for w, p in zip(todo, ex.map(lambda w: _safe(profile, w, t0, rank), todo)):
            if isinstance(p, Exception):
                print("profile fail", w, p, file=sys.stderr)
            else:
                prof[w] = p
    save(rpath(f"profile_{label}.json"), prof)
    print(label, "profiles", len(prof), "mm-like", sum(p["mm_like"] for p in prof.values()), file=sys.stderr)
    if "--profile-only" in sys.argv:
        return
    # 2. signals in [T0, T1)
    with cf.ThreadPoolExecutor(3) as ex:
        acts = dict(zip(wallets, ex.map(lambda w: _safe(activity, w, t0), wallets)))
    eps, meta = {}, {}
    for w in wallets:
        if isinstance(acts[w], Exception):
            print("activity fail", w, acts[w], file=sys.stderr)
            meta[w] = {"error": str(acts[w])}
            continue
        rows, trunc = acts[w]
        es = episodes(rows, t1, trunc)
        p = prof.get(w) or {}
        for e in es:
            e["wallet"] = w
            e["cat"] = category(e.get("event"), e.get("slug"))
            e["f_conv"] = bool(p.get("conviction_usdc") is not None and e["lusdc"] >= p["conviction_usdc"])
            e["f_spec"] = bool(p.get("top_cat") and e["cat"] == p["top_cat"])
            e["f_band"] = PRICE_BAND[0] <= e["lpx"] <= PRICE_BAND[1]
            e["f_dir"] = not p.get("mm_like", False)
        eps[w] = es
        meta[w] = {"rows": len(rows), "truncated": trunc, "signals": len(es),
                   "truncated_at": rows[-1]["timestamp"] if trunc and rows else None,
                   "A": sum(1 for e in es if e["f_conv"] or (e["f_spec"] and e["f_band"]))}
    del acts
    # 3. sample (stratified per leader) and consensus per group
    rnd = random.Random(int(t0))
    priced = []
    for w, es in eps.items():
        A = [e for e in es if e["f_conv"] or (e["f_spec"] and e["f_band"])]
        B = [e for e in es if not (e["f_conv"] or (e["f_spec"] and e["f_band"]))]
        for stratum, xs, k in (("A", A, SAMPLE_A), ("B", B, SAMPLE_B)):
            pick = rnd.sample(xs, k) if len(xs) > k else list(xs)
            for e in pick:
                priced.append(dict(e, kind="leader", stratum=stratum, weight=len(xs) / len(pick)))
    cons_meta = {}
    for g, ws in (("monthly10", L["monthly"][:10]), ("monthly20", L["monthly"]),
                  ("alltime10", L["alltime"][:10]), ("alltime20", L["alltime"])):
        cs = consensus(eps, ws)
        pick = rnd.sample(cs, SAMPLE_CONS) if len(cs) > SAMPLE_CONS else cs
        cons_meta[g] = {"signals": len(cs), "priced": len(pick)}
        for c in pick:
            c["cat"] = category(c.get("event"), c.get("slug"))
            priced.append(dict(c, kind="consensus", group=g, weight=len(cs) / len(pick)))
    save(rpath(f"signals_{label}.json"), {"wallets": meta, "consensus": cons_meta})
    print(label, "signals", sum(len(v) for v in eps.values()), "priced", len(priced), "markets",
          len({e["cond"] for e in priced}), file=sys.stderr)
    del eps
    # 4. price
    since = collections.defaultdict(lambda: 1e12)
    by_cond = collections.defaultdict(list)
    for e in priced:
        since[e["cond"]] = min(since[e["cond"]], e["t"])
        by_cond[e["cond"]].append(e)
    rates = F.fee_rates(since)
    pay = F.payouts({e["token"] for e in priced})
    out = []
    items = sorted(since.items(), key=lambda x: x[1])
    with cf.ThreadPoolExecutor(4) as ex:
        futs = [ex.submit(price_cond, c, s, by_cond[c], rates, pay) for c, s in items]
        for j, f in enumerate(cf.as_completed(futs)):
            try:
                out += f.result()
            except Exception as e2:
                print("price fail", e2, file=sys.stderr)
            if j % 250 == 0:
                print(label, "market", j, len(items), file=sys.stderr)
                save(rpath(f"copies_{label}.json"), out)
    save(rpath(f"copies_{label}.json"), out)
    print(label, "copies", len(out))


def _safe(f, *a):
    try:
        return f(*a)
    except Exception as e:
        return e


if __name__ == "__main__":
    main()
