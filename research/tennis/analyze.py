"""Pre-match returns and calibration on settled Kalshi tennis match-winner markets.
Inputs: data/settled_{S}.json, data/candles_{S}.json (download_settled.py, pull_candles.py).
Output: printed tables + data/results.json.  Run: python3 analyze.py [--lag 2]

Match start is not in the market data (occurrence_datetime is a schedule placeholder that is often
after the match ended), so start is inferred: the first hourly candle whose combined volume across
the event's two markets is >= 5% of the event's total volume (tennis volume is overwhelmingly
in-play). The pre-match quote is the last candle closing at least LAG hours before that candle's end
(LAG=1: quote <= start, typically 0-1 h before; LAG=2 adds a further hour of safety)."""
import sys, os, json, random, collections, math
import datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tk import DATA

TIERS = [('ATP', 'KXATPMATCH', True), ('WTA', 'KXWTAMATCH', True),
         ('ATP Challenger', 'KXATPCHALLENGERMATCH', False), ('WTA 125', 'KXWTACHALLENGERMATCH', False),
         ('ITF men', 'KXITFMATCH', False), ('ITF women', 'KXITFWMATCH', False)]
LAG = int(sys.argv[sys.argv.index('--lag') + 1]) if '--lag' in sys.argv else 1
MAXSPREAD = 6
NOVOID = '--exclude-void' in sys.argv
EARLY = '--early' in sys.argv  # quote = first two-sided candle >= 3 h after listing (and before the cut)
BANDS = [(0.02, 0.15), (0.15, 0.30), (0.30, 0.45), (0.45, 0.55), (0.55, 0.70), (0.70, 0.85), (0.85, 0.98)]
random.seed(7)


def ts(s):
    return int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())


def taker_fee(p):
    return 0.07 * p * (1 - p)


def maker_fee(p, charged):
    return 0.0175 * p * (1 - p) if charged else 0.0


def load(series, maker_charged):
    ms = json.load(open(os.path.join(DATA, f'settled_{series}.json')))
    cs = json.load(open(os.path.join(DATA, f'candles_{series}.json')))
    ev = collections.defaultdict(list)
    for m in ms:
        ev[m['event_ticker']].append(m)
    recs, diag = [], collections.Counter()
    for e, mm in ev.items():
        if len(mm) != 2:
            diag['event_not_2_markets'] += 1
            continue
        vol = collections.Counter()
        total = 0
        for m in mm:
            for t, b, a, v in cs.get(m['ticker'], []):
                vol[t] += v
                total += v
        if total <= 0:
            diag['no_volume'] += 1
            continue
        flag = next((t for t in sorted(vol) if vol[t] >= 0.05 * total), None)
        if flag is None:
            diag['no_flag'] += 1
            continue
        cut = flag - 3600 * LAG
        pre_vol = sum(v for t, v in vol.items() if t <= cut)
        quotes = {}
        for m in mm:
            rows = [r for r in cs.get(m['ticker'], []) if r[0] <= cut]
            if not rows:
                continue
            t, b, a, v = rows[-1]
            late = (b, a)
            if EARLY:
                op = ts(m['open_time'])
                er = [r for r in rows if r[0] >= op + 3 * 3600 and r[1] and r[2] and 0 < r[1] < r[2] < 100]
                if not er or er[0][0] > cut - 3 * 3600:
                    continue
                t, b, a, v = er[0]
            prev = [r for r in rows if r[0] <= t - 3600]
            quotes[m['ticker']] = dict(t=t, b=b, a=a, prev=prev[-1] if prev else None, late=late)
        if len(quotes) < 1:
            diag['no_prematch_candle'] += 1
            continue
        close = ts(mm[0]['close_time'])
        for m in mm:
            q = quotes.get(m['ticker'])
            if not q:
                continue
            b, a = q['b'], q['a']
            if b is None or a is None or not (0 < b < a < 100):
                diag['one_sided_quote'] += 1
                continue
            sv = float(m['settlement_value_dollars'])
            if NOVOID and m['result'] not in ('yes', 'no'):
                continue
            other = [x for x in mm if x['ticker'] != m['ticker']][0]
            oq = quotes.get(other['ticker'])
            recs.append(dict(ticker=m['ticker'], event=e, day=dt.datetime.utcfromtimestamp(q['t']).strftime('%Y-%m-%d'),
                             b=b / 100, a=a / 100, spread=a - b, y=sv, scalar=m['result'] not in ('yes', 'no'),
                             hours_before_close=(close - q['t']) / 3600, flag_to_close=(close - flag) / 3600,
                             pre_vol=pre_vol, total_vol=total, maker_charged=maker_charged,
                             ob=(oq['b'] / 100 if oq and oq['b'] else None), oa=(oq['a'] / 100 if oq and oq['a'] else None),
                             dmid=(None if not q['prev'] or q['prev'][1] is None or q['prev'][2] is None else
                                   (b + a - q['prev'][1] - q['prev'][2]) / 200),
                             late_mid=(None if not q['late'][0] or not q['late'][1] else (q['late'][0] + q['late'][1]) / 200),
                             where=m['where']))
    return recs, diag


def bets(r):
    """(strategy, price paid, cost incl. fee, payout) for one market quote."""
    b, a, y, mc = r['b'], r['a'], r['y'], r['maker_charged']
    out = [('YES taker @ask', a, a + taker_fee(a), y),
           ('NO taker @1-bid', 1 - b, 1 - b + taker_fee(1 - b), 1 - y),
           ('YES maker @bid (if filled)', b, b + maker_fee(b, mc), y),
           ('NO maker @1-ask (if filled)', 1 - a, 1 - a + maker_fee(1 - a, mc), 1 - y)]
    if r['ob'] is not None and r['oa'] is not None and 0 < r['ob'] < r['oa'] < 1:
        # cheapest way to own "this player wins": his YES ask, or NO on the opponent's market at 1 - opp bid
        p = min(a, 1 - r['ob'])
        out.append(('best route taker', p, p + taker_fee(p), y))
    return out


def roi(sample):
    c = sum(x[1] for x in sample)
    return (sum(x[2] for x in sample) - c) / c if c else float('nan')


def boot(byday, fn, n=1000):
    days = list(byday)
    vals = []
    for _ in range(n):
        s = [x for d in random.choices(days, k=len(days)) for x in byday[d]]
        if s:
            v = fn(s)
            if v == v:
                vals.append(v)
    vals.sort()
    return vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]


def table(recs, label, results, strategies=None):
    rows = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in recs:
        if r['spread'] > MAXSPREAD:
            continue
        for strat, px, cost, pay in bets(r):
            for lo, hi in BANDS:
                if lo <= px < hi:
                    rows[(strat, lo, hi)][r['day']].append((px, cost, pay))
            rows[(strat, 0.5, 1)][r['day']].append((px, cost, pay)) if px >= 0.5 else rows[(strat, 0, 0.5)][r['day']].append((px, cost, pay))
    print(f"\n=== {label}: returns after fees, quote spread <= {MAXSPREAD}c, lag {LAG} h ===")
    for strat in strategies or ['YES taker @ask', 'NO taker @1-bid', 'best route taker', 'YES maker @bid (if filled)', 'NO maker @1-ask (if filled)']:
        print(f"  {strat}")
        for lo, hi in BANDS + [(0, 0.5), (0.5, 1)]:
            byday = rows.get((strat, lo, hi))
            if not byday:
                continue
            allx = [x for v in byday.values() for x in v]
            if len(allx) < 30:
                continue
            s = [(px, c, p) for px, c, p in allx]
            r0 = (sum(p for _, _, p in s) - sum(c for _, c, _ in s)) / sum(c for _, c, _ in s)
            fn = lambda smp: (sum(p for _, _, p in smp) - sum(c for _, c, _ in smp)) / sum(c for _, c, _ in smp)
            lo95, hi95 = boot(byday, fn, 600)
            avgpx = sum(px for px, _, _ in s) / len(s)
            win = sum(p for _, _, p in s) / len(s)
            tag = {(0, 0.5): 'all < 0.50', (0.5, 1): 'all >= 0.50'}.get((lo, hi), f'{lo:.2f}-{hi:.2f}')
            print(f"    {tag:11} n={len(s):5} days={len(byday):3} avg px {avgpx:.3f} won {win*100:5.1f}%  ROI {r0*100:+6.1f}%  95% [{lo95*100:+.1f}%, {hi95*100:+.1f}%]")
            results.append(dict(tier=label, strategy=strat, lo=lo, hi=hi, n=len(s), days=len(byday), avg_price=round(avgpx, 4),
                                won=round(win, 4), roi=round(r0, 4), ci=[round(lo95, 4), round(hi95, 4)], lag=LAG))


def calib(recs, label, results):
    byband = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in recs:
        if r['spread'] > MAXSPREAD:
            continue
        mid = (r['a'] + r['b']) / 2
        k = min(int(mid * 10), 9)
        byband[k][r['day']].append((mid, r['y']))
    print(f"  calibration of the mid ({label})")
    for k in sorted(byband):
        byday = byband[k]
        s = [x for v in byday.values() for x in v]
        if len(s) < 30:
            continue
        fn = lambda smp: sum(y for _, y in smp) / len(smp) - sum(m for m, _ in smp) / len(smp)
        lo95, hi95 = boot(byday, fn, 600)
        d = fn(s)
        print(f"    mid {k/10:.1f}-{(k+1)/10:.1f} n={len(s):5} avg mid {sum(m for m,_ in s)/len(s):.3f} won {sum(y for _,y in s)/len(s):.3f}  won-mid {d*100:+5.1f} pts  95% [{lo95*100:+.1f}, {hi95*100:+.1f}]")
        results.append(dict(tier=label, strategy='calibration', lo=k / 10, hi=(k + 1) / 10, n=len(s), diff=round(d, 4), ci=[round(lo95, 4), round(hi95, 4)], lag=LAG))


def describe(recs, diag, label):
    if not recs:
        return
    sp = sorted(r['spread'] for r in recs)
    hb = sorted(r['hours_before_close'] for r in recs)
    fc = sorted(r['flag_to_close'] for r in recs)
    ev = {r['event']: r for r in recs}
    pv = sorted(r['pre_vol'] for r in ev.values())
    tv = sorted(r['total_vol'] for r in ev.values())
    share = sum(r['pre_vol'] for r in ev.values()) / max(1, sum(r['total_vol'] for r in ev.values()))
    dm = [abs(r['dmid']) for r in recs if r['dmid'] is not None]
    over = [r['a'] + r['oa'] - 1 for r in recs if r['oa'] and r['a'] and r['oa'] > 0]
    arb = sum(1 for r in recs if r['oa'] and r['a'] + r['oa'] < 1)
    q = lambda v, f: v[min(len(v) - 1, int(f * len(v)))]
    print(f"\n--- {label}: {len(ev)} matches, {len(recs)} market quotes; skipped {dict(diag)}")
    print(f"  spread at quote (c): median {q(sp,.5)}, p90 {q(sp,.9)}; share <= {MAXSPREAD}c {sum(s<=MAXSPREAD for s in sp)/len(sp):.0%}")
    print(f"  quote taken {q(hb,.5):.1f} h before close (p10 {q(hb,.1):.1f}, p90 {q(hb,.9):.1f}); inferred-start candle to close median {q(fc,.5):.1f} h")
    print(f"  volume per match (both markets, contracts): pre-match median {q(pv,.5):,.0f}, total median {q(tv,.5):,.0f}; pre-match share of all volume {share:.1%}")
    print(f"  |mid change| over the hour before the quote: median {q(sorted(dm),.5)*100:.1f}c, share > 10c {sum(x>0.10 for x in dm)/max(1,len(dm)):.1%}")
    if over:
        over.sort()
        print(f"  ask(A)+ask(B)-1 (taker overround): median {q(over,.5)*100:.1f}c; quotes with ask sum < $1: {arb}")
    print(f"  walkover/void (paid 0.5 or other): {sum(r['scalar'] for r in recs)} market quotes")


def main():
    results = []
    allrecs = {}
    for label, ser, mc in TIERS:
        recs, diag = load(ser, mc)
        allrecs[label] = recs
        describe(recs, diag, label)
    groups = [('ATP+WTA main tour', ['ATP', 'WTA']), ('Challenger + WTA 125', ['ATP Challenger', 'WTA 125']),
              ('ITF (men+women)', ['ITF men', 'ITF women']), ('ALL tennis', [t for t, _, _ in TIERS])]
    for label, ts_ in groups:
        recs = [r for t in ts_ for r in allrecs[t]]
        table(recs, label, results)
        calib(recs, label, results)
    for label, _, _ in TIERS:
        table(allrecs[label], label, results, ['YES taker @ask', 'NO taker @1-bid', 'YES maker @bid (if filled)'])
    tag = f"lag{LAG}" + ('_early' if EARLY else '') + ('_novoid' if NOVOID else '')
    json.dump(results, open(os.path.join(DATA, f'results_{tag}.json'), 'w'), indent=0)
    if EARLY:
        for label, keep in [('main tour', ['ATP', 'WTA']), ('Challenger+125', ['ATP Challenger', 'WTA 125']), ('ITF', ['ITF men', 'ITF women'])]:
            s_ = [r for t in keep for r in allrecs[t] if r['late_mid'] is not None and not r['scalar'] and r['spread'] <= MAXSPREAD]
            if not s_:
                continue
            em = [((r['a'] + r['b']) / 2, r['late_mid'], r['y']) for r in s_]
            be = sum((e - y) ** 2 for e, _, y in em) / len(em)
            bl = sum((l - y) ** 2 for _, l, y in em) / len(em)
            mv = sorted(abs(l - e) for e, l, _ in em)
            hrs = sorted(r['hours_before_close'] for r in s_)
            print(f"early vs pre-match mid ({label}, n={len(em)}): early quote median {hrs[len(hrs)//2]:.1f} h before close; Brier early {be:.4f} vs pre-match {bl:.4f}; |move| median {mv[len(mv)//2]*100:.1f}c, p90 {mv[int(.9*len(mv))]*100:.1f}c")
    # favourite-longshot slope on one market per event (the alphabetically first), mid as predictor
    recs = [r for t in allrecs for r in allrecs[t] if r['spread'] <= MAXSPREAD]
    one = {}
    for r in recs:
        one.setdefault(r['event'], r)
    for label, keep in [('main tour', {'ATP', 'WTA'}), ('lower tiers', {'ATP Challenger', 'WTA 125', 'ITF men', 'ITF women'})]:
        tick = {r['ticker'] for t in keep for r in allrecs[t]}
        s = [((r['a'] + r['b']) / 2, r['y']) for r in one.values() if r['ticker'] in tick and not r['scalar']]
        n = len(s)
        mx = sum(m for m, _ in s) / n
        my = sum(y for _, y in s) / n
        beta = sum((m - mx) * (y - my) for m, y in s) / sum((m - mx) ** 2 for m, _ in s)
        brier = sum((m - y) ** 2 for m, y in s) / n
        print(f"\nOLS won ~ mid ({label}, one market per match, n={n}): slope {beta:.3f} (1 = calibrated, >1 = favourite-longshot bias), Brier {brier:.4f}")


if __name__ == '__main__':
    main()
