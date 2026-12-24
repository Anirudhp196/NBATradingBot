"""Step 2d: market-only numbers (liquidity, calibration, taker and resting-bid returns) -> results_market.txt
Run after build.py."""
import json, collections, statistics as stt, sys
sys.path.insert(0, '.')
from common import fee, two_sided, roi_ci, fmt

OUT = []


def P(*a):
    s = ' '.join(str(x) for x in a)
    print(s); OUT.append(s)


def main():
    R = json.load(open('rows.json'))
    LABELS = ['D-1 11:00', 'D-1 20:00', 'D 08:00', 'D 12:00', 'D 16:00', 'D 19:00', 'D 21:00']
    dates = sorted(set(r['date'] for r in R))
    P(f"Sample: {len(set(r['ticker'] for r in R))} markets, {len(set((r['series'], r['date']) for r in R))} city-days, "
      f"{len(set(r['series'] for r in R))} cities, {dates[0]} to {dates[-1]}")

    # ---------- liquidity ----------
    P('\n== Liquidity: contracts traded per city-day (sum over the 6 brackets), and spreads ==')
    vol = collections.defaultdict(dict)
    for r in R:
        vol[r['series']][r['ticker']] = r['vol']
    for s in sorted(vol):
        perday = collections.defaultdict(float)
        for t, v in vol[s].items():
            perday[t.split('-')[1]] += v
        v = sorted(perday.values())
        P(f"  {s:11s} median {stt.median(v):8.0f}  p25 {v[len(v)//4]:7.0f}  p75 {v[3*len(v)//4]:8.0f}  (n={len(v)})")
    for lab in LABELS:
        sp = [r['ask'] - r['bid'] for r in R if r['t'] == lab and r['bid'] and r['ask'] and 0 < r['bid'] < r['ask'] < 1
              and 0.1 <= (r['bid'] + r['ask']) / 2 <= 0.9]
        if sp:
            sp.sort()
            P(f"  {lab}: brackets with mid 10-90c: n={len(sp)} median spread {stt.median(sp)*100:.0f}c, p75 {sp[3*len(sp)//4]*100:.0f}c,"
              f" share <=2c {sum(x <= 0.02 + 1e-9 for x in sp)/len(sp):.0%}")

    # ---------- calibration ----------
    P('\n== Calibration of the mid (two-sided quotes, spread <= 6c) ==')
    bands = [(0, .05), (.05, .15), (.15, .3), (.3, .5), (.5, .7), (.7, .85), (.85, .95), (.95, 1)]
    for lab in LABELS:
        rs = [r for r in R if r['t'] == lab and two_sided(r)]
        line = []
        for lo, hi in bands:
            x = [r for r in rs if lo <= (r['bid'] + r['ask']) / 2 < hi]
            if len(x) >= 20:
                line.append(f"{lo*100:.0f}-{hi*100:.0f}: {sum(r['y'] for r in x)/len(x)*100:.0f}% at {stt.mean((r['bid']+r['ask'])/2 for r in x)*100:.0f} (n={len(x)})")
        P(f"  {lab}: " + '; '.join(line))

    # ---------- taker / maker by band ----------
    pb = [(0.02, 0.10), (0.10, 0.30), (0.30, 0.50), (0.50, 0.70), (0.70, 0.90), (0.90, 0.98)]


    def side_trades(rs, side, mode):
        out = []
        for r in rs:
            if side == 'YES':
                p = r['ask'] if mode == 'taker' else r['bid']
                win = r['y']
                fill = {'taker': True, 'all': True, 'strict': r['yfill_strict'], 'touch': r['yfill_touch']}[mode]
            else:
                p = 1 - r['bid'] if mode == 'taker' else 1 - r['ask']
                win = 1 - r['y']
                fill = {'taker': True, 'all': True, 'strict': r['nfill_strict'], 'touch': r['nfill_touch']}[mode]
            if fill:
                out.append((r['date'], p, p + (fee(p) if mode == 'taker' else 0), win))
        return out


    for lab in ['D-1 11:00', 'D-1 20:00', 'D 08:00', 'D 12:00', 'D 16:00']:
        rs = [r for r in R if r['t'] == lab and two_sided(r)]
        P(f'\n== {lab}: buy at the ask (taker fee 0.07p(1-p)) / resting bid at the best bid (no fee) ==')
        for side in ['YES', 'NO']:
            for mode in ['taker', 'all', 'strict']:
                tr = side_trades(rs, side, mode)
                parts = []
                for lo, hi in pb:
                    x = [(d, c, w) for d, p, c, w in tr if lo <= p < hi]
                    res = roi_ci(x, 400)
                    if res and res[0] >= 30:
                        parts.append(f"{lo*100:.0f}-{hi*100:.0f}c {res[2]*100:+.1f}% [{res[3]*100:+.0f},{res[4]*100:+.0f}] n={res[0]}")
                allr = roi_ci([(d, c, w) for d, p, c, w in tr if 0.02 <= p < 0.98], 400)
                P(f"  {side} {mode:6s} all 2-98c: {fmt(allr)}")
                P('      ' + ' | '.join(parts))
        tot = [r for r in rs]
        P(f"  fill rates of a bid joined at the best bid (until close): YES strict {sum(r['yfill_strict'] for r in tot)/len(tot):.0%}"
          f" touch {sum(r['yfill_touch'] for r in tot)/len(tot):.0%}; NO strict {sum(r['nfill_strict'] for r in tot)/len(tot):.0%}")


    open('results_market.txt', 'w').write('\n'.join(OUT) + '\n')


if __name__ == '__main__':
    main()
