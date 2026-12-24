"""Step 2e: does the market move before or after NBM forecast revisions?
Hourly market-implied mean high (mid-weighted bracket centres) per city-day; NBM runs 12Z D-1, 18Z D-1,
00Z D, 06Z D; revision = TXN(run) - TXN(run - 6 h).  Slope and correlation of the market's move in
windows around each run's initialisation time t0 (NBM text is out about t0+1..2 h).  -> results_leadlag.txt"""
import json, sys, collections, statistics as stt, datetime as dt
sys.path.insert(0, '.')
from download import CITIES
from build import nbm_index, ev_date, bounds

settled = json.load(open('settled.json')); hist = json.load(open('settled_hist.json'))
C = json.load(open('candles.json'))
OUT = []
def P(*a):
    s = ' '.join(str(x) for x in a); print(s); OUT.append(s)

WIN = [(-6, -2), (-2, 0), (0, 2), (2, 4), (4, 8)]
acc = {w: [] for w in WIN}
mae_by_hour = collections.defaultdict(list)
for s, (st, tzn, lat, lon) in CITIES.items():
    nb = nbm_index(st)
    ev = collections.defaultdict(list)
    for m in settled[s] + hist[s]:
        if m['ticker'] in C and m['result'] in ('yes', 'no'):
            ev[m['event_ticker']].append(m)
    for e, ms in ev.items():
        if len(ms) < 6:
            continue
        D = ev_date(e)
        out = None
        try:
            out = float(ms[0]['expiration_value'])
        except (TypeError, ValueError):
            continue
        series = {}
        for m in ms:
            lo, hi = bounds(m)
            c = (lo + hi) / 2 if lo > -90 and hi < 190 else (hi - 1 if lo < -90 else lo + 1)
            for k in C[m['ticker']]:
                if k[1] is None or k[2] is None:
                    continue
                series.setdefault(k[0], []).append(((k[1] + k[2]) / 2, c))
        mm = {t: sum(p * c for p, c in v) / sum(p for p, c in v) for t, v in series.items()
              if len(v) == 6 and sum(p for p, c in v) > 0.5}
        if not mm:
            continue
        close = max(mm)
        for t, v in mm.items():
            mae_by_hour[(close - t) // 3600].append(abs(v - out))
        for h0 in [(D - dt.timedelta(days=1), 12), (D - dt.timedelta(days=1), 18), (D, 0), (D, 6)]:
            t0 = int(dt.datetime.combine(h0[0], dt.time(h0[1]), dt.timezone.utc).timestamp())
            if t0 not in nb or t0 - 6 * 3600 not in nb or D not in nb[t0] or D not in nb[t0 - 6 * 3600]:
                continue
            rev = nb[t0][D][0] - nb[t0 - 6 * 3600][D][0]
            for w in WIN:
                a, b = t0 + w[0] * 3600, t0 + w[1] * 3600
                if a in mm and b in mm:
                    acc[w].append((rev, mm[b] - mm[a]))


def slope(xy):
    xs = [x for x, _ in xy]; ys = [y for _, y in xy]
    mx, my = stt.mean(xs), stt.mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs); sxy = sum((x - mx) * (y - my) for x, y in xy)
    syy = sum((y - my) ** 2 for y in ys)
    return sxy / sxx, sxy / (sxx * syy) ** 0.5


P('NBM revision (6-hourly runs) vs move in the market-implied mean high, by window around run init t0')
for w in WIN:
    if len(acc[w]) > 30:
        b, r = slope(acc[w])
        P(f"  window t0{w[0]:+d}h..t0{w[1]:+d}h: n={len(acc[w])} slope {b:+.3f} F per F of revision, corr {r:+.2f}")
P('  (NBM text is published roughly t0+1..2 h; a move before that means the market had the news from elsewhere)')
P('\nMarket-implied mean high: MAE vs settled high by hours before close (close = 11:59 PM local on day D)')
for h in sorted(mae_by_hour):
    if h >= 3 and h % 3 == 0 and len(mae_by_hour[h]) > 100:   # the candle at close has an emptied book
        P(f"  {h:3d} h before close: MAE {stt.mean(mae_by_hour[h]):.2f}F (n={len(mae_by_hour[h])})")
open('results_leadlag.txt', 'w').write('\n'.join(OUT) + '\n')
