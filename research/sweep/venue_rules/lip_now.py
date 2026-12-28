"""What a small resting order would earn from Kalshi's Liquidity Incentive Program right now, from live public books.

Scoring as filed (CFTC filing 2026-12-15, Appendix B; same as help.kalshi.com 2026-11-04): each second a snapshot.
Per side (YES bids; NO bids, a YES ask counting as a NO bid), walk from the best bid down, adding whole price levels,
until the cumulative size reaches the Target Size T; the Reference Price is the first level where the cumulative size
reaches T/5. Each qualifying order scores size x 0.5^(ticks below the reference) (full credit at or above it). Your
share of a side = your score / all qualifying scores. A snapshot counts only if both sides reach T. Payout per day =
daily reward x average over snapshots of (your YES share + your NO share) / 2 x (counted snapshots / all snapshots).

So an order resting at the reference price earns, per day, about R/2 x size / (D + size), where D is the side's
weighted qualifying size. This script samples active programs (up to K per series), reads each book once, and
reports: whether both sides qualify, D, the reference price, and the reward per dollar of collateral per day for a
$10 order resting at the reference price (YES side and NO side), before any loss from being filled.

One reading per market (books change; competitors add size when rewards are visible), so this is a snapshot.
Reads only. Run from the project folder: python3 research/sweep/venue_rules/lip_now.py [K]"""
import collections
import gzip
import json
import os
import random
import sys
import time

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PER_SERIES = int(sys.argv[1]) if len(sys.argv) > 1 else 2
STAKE = 10.0


def tick_of(levels):
    for p, _ in levels:
        if abs(round(p * 100) - p * 100) > 1e-6:
            return 0.001
    return 0.01


def side_stats(levels, target, tick, df=0.5, stake=STAKE):
    """levels: [(price, size)] of one side's bids, best first. Returns qualifying stats, or None if the side
    does not reach the target size."""
    cum, ref, qual = 0.0, None, []
    for p, q in levels:
        cum += q
        qual.append((p, q))
        if ref is None and cum >= target / 5 - 1e-9:
            ref = p
        if cum >= target - 1e-9:
            break
    else:
        return dict(ok=False, depth=cum, best=levels[0][0] if levels else None)
    mult = lambda p: 1.0 if p >= ref - 1e-9 else df ** round((ref - p) / tick)
    D = sum(q * mult(p) for p, q in qual)
    s = stake / ref if ref > 0 else 0
    share = s / (D + s) if s else 0
    cap_full = sum(q * p for p, q in qual if p >= ref - 1e-9)
    return dict(ok=True, best=levels[0][0], ref=ref, D=D, n_levels=len(qual), share=share, shares=s,
                cap_full=cap_full, cap_all=sum(q * p for p, q in qual))


def main(only=None, out_name="lip_now.json"):
    progs = json.load(gzip.open(os.path.join(HERE, "programs.json.gz"), "rt"))
    act = [p for p in progs if p["_status"] == "active" and p["incentive_type"] == "liquidity"
           and (not only or p.get("series_ticker") in only)]
    by = collections.defaultdict(list)
    for p in act:
        by[p.get("series_ticker") or "?"].append(p)
    rnd = random.Random(11)
    sample = []
    for s, ps in sorted(by.items()):
        sample += rnd.sample(ps, min(PER_SERIES, len(ps)))
    print(f"{len(act)} active programs in {len(by)} series; sampling {len(sample)}", flush=True)
    # market details, 20 a call
    info = {}
    tks = [p["market_ticker"] for p in sample]
    for i in range(0, len(tks), 20):
        d = K.kalshi("/markets", ttl=3600, tickers=",".join(tks[i:i + 20]), limit=20)
        for m in d.get("markets", []):
            info[m["ticker"]] = m
    out = []
    t0 = time.time()
    for i, p in enumerate(sample):
        tk = p["market_ticker"]
        try:
            ob = K.kalshi(f"/markets/{tk}/orderbook", ttl=3600).get("orderbook_fp") or {}
        except Exception as e:  # noqa: BLE001
            out.append(dict(ticker=tk, err=str(e)))
            continue
        yes = sorted(((float(a), float(b)) for a, b in ob.get("yes_dollars") or []), reverse=True)
        no = sorted(((float(a), float(b)) for a, b in ob.get("no_dollars") or []), reverse=True)
        tick = tick_of(yes + no)
        T = float(p.get("target_size_fp") or 0)
        df = (p.get("discount_factor_bps") or 5000) / 1e4
        days = max((K.ts(p["end_date"]) - K.ts(p["start_date"])) / 86400, 1 / 24)
        R = p["period_reward"] / 1e4 / days
        ys, ns = side_stats(yes, T, tick, df), side_stats(no, T, tick, df)
        both = ys["ok"] and ns["ok"]
        m = info.get(tk, {})
        row = dict(ticker=tk, series=p.get("series_ticker"), desc=p.get("incentive_description"), R_day=R, T=T, df=df,
                   tick=tick, both=both, yes=ys, no=ns, end=p["end_date"], close=m.get("close_time"),
                   volume=float(m.get("volume_fp") or 0), oi=float(m.get("open_interest_fp") or 0),
                   yes_bid=m.get("yes_bid_dollars"), yes_ask=m.get("yes_ask_dollars"))
        for k, st in (("yes", ys), ("no", ns)):
            if both and st["ok"]:
                row[k + "_earn_day"] = R / 2 * st["share"]            # $ a day for the $10 order, before fills
                row[k + "_per_dollar_day"] = row[k + "_earn_day"] / STAKE
        out.append(row)
        if i % 100 == 99:
            print(f"  {i + 1} books, {time.time() - t0:.0f} s", flush=True)
    with open(os.path.join(HERE, out_name), "w") as f:
        json.dump(out, f)
    report(out)


def q(a, x):
    return a[min(int(x * len(a)), len(a) - 1)] if a else float("nan")


def report(out):
    ok = [r for r in out if "err" not in r]
    both = [r for r in ok if r["both"]]
    print(f"\n{len(ok)} books read; both sides at target size (snapshot counts): {len(both)} ({len(both) / max(len(ok), 1):.0%})")
    one = [r for r in ok if not r["both"] and (r["yes"]["ok"] or r["no"]["ok"])]
    print(f"  one side only: {len(one)}; neither: {len(ok) - len(both) - len(one)}")
    rates = sorted(max(r.get("yes_per_dollar_day", 0), r.get("no_per_dollar_day", 0)) for r in both)
    print(f"  better side, reward per $ of collateral per day for a $10 order at the reference price:")
    print(f"    median {100 * q(rates, .5):.2f}%  p25 {100 * q(rates, .25):.2f}%  p75 {100 * q(rates, .75):.2f}%  p90 {100 * q(rates, .9):.2f}%")
    for side in ("yes", "no"):
        rs = sorted(r[side + "_per_dollar_day"] for r in both if side + "_per_dollar_day" in r)
        refs = sorted(r[side]["ref"] for r in both)
        print(f"    {side.upper()} side: median {100 * q(rs, .5):.2f}%/day, ref price median {q(refs, .5):.2f}")
    # by reference price band of the cheaper side
    print("  by the reference price of the side (both sides counted separately):")
    bands = [(0, .05), (.05, .15), (.15, .35), (.35, .65), (.65, .85), (.85, .96), (.96, 1.0)]
    for lo, hi in bands:
        rs = sorted(r[s + "_per_dollar_day"] for r in both for s in ("yes", "no") if lo <= r[s]["ref"] < hi)
        if rs:
            print(f"    ref {lo:.2f}-{hi:.2f}: n {len(rs):4}  median {100 * q(rs, .5):6.2f}%/day  p90 {100 * q(rs, .9):6.2f}%")
    # $ per day per market and the size already there
    Ds = sorted(min(r["yes"]["D"], r["no"]["D"]) for r in both)
    print(f"  weighted qualifying size D on the thinner side: median {q(Ds, .5):,.0f} contracts (target sizes "
          f"{collections.Counter(r['T'] for r in ok).most_common(4)})")
    # top series by median per-dollar rate (both sides ok)
    bys = collections.defaultdict(list)
    for r in both:
        bys[r["series"]].append(r)
    print("  highest-rate markets (better side), with reward per day and the side's reference price:")
    top = sorted(both, key=lambda r: -max(r.get("yes_per_dollar_day", 0), r.get("no_per_dollar_day", 0)))[:25]
    for r in top:
        s = "yes" if r.get("yes_per_dollar_day", 0) >= r.get("no_per_dollar_day", 0) else "no"
        print(f"    {r['ticker']:40} R ${r['R_day']:6.1f}/day  {s.upper()} ref {r[s]['ref']:.3f}  D {r[s]['D']:9,.0f}  "
              f"{100 * r[s + '_per_dollar_day']:6.2f}%/day  vol {r['volume']:,.0f}")


if __name__ == "__main__":
    # lip_now.py K            -> up to K markets per series, all active series, lip_now.json
    # lip_now.py K S1,S2,...  -> only those series, lip_now_series.json
    # lip_now.py K report [file]
    if len(sys.argv) > 2 and sys.argv[2] == "report":
        report(json.load(open(os.path.join(HERE, sys.argv[3] if len(sys.argv) > 3 else "lip_now.json"))))
    elif len(sys.argv) > 2:
        main(set(sys.argv[2].split(",")), "lip_now_series.json")
    else:
        main()
