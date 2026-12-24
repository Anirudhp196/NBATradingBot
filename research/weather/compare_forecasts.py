"""Step 3i: point-forecast accuracy at D-1 20:00 local: Open-Meteo previous-day hourly max (ECMWF, GFS),
NBM text TXN, and the Kalshi market-implied mean, on the same city-days.  -> results_forecasts.txt"""
import json, statistics as st, collections
om = json.load(open('om_max.json')); R = json.load(open('rows.json'))
ev = collections.defaultdict(list)
for r in R:
    if r['t'] == 'D-1 20:00' and r['bid'] is not None and r['ask'] is not None:
        ev[(r['series'], r['date'])].append(r)
e = collections.defaultdict(lambda: collections.defaultdict(list))
for (s, d), rs in ev.items():
    out = rs[0]['settle'] if rs[0]['settle'] is not None else rs[0]['cli']
    if out is None or len(rs) < 6 or rs[0].get('nbm') is None or d not in om.get(s, {}):
        continue
    w = [((r['bid'] + r['ask']) / 2, (r['lo'] + r['hi']) / 2 if r['lo'] > -90 and r['hi'] < 190 else (r['hi'] - 1 if r['lo'] < -90 else r['lo'] + 1)) for r in rs]
    e['market mean'][s].append(out - sum(p * c for p, c in w) / sum(p for p, c in w))
    e['NBM TXN'][s].append(out - rs[0]['nbm'])
    for m in ('ecmwf_ifs025', 'gfs_seamless'):
        if m in om[s][d]:
            e[m][s].append(out - om[s][d][m])
lines = ['Error = settled high - forecast, D-1 20:00 local, same city-days']
for k, bc in e.items():
    a = [x for v in bc.values() for x in v]
    deb = [x - st.mean(v) for v in bc.values() for x in v]
    lines.append(f"  {k:14s} n={len(a)} MAE {st.mean(abs(x) for x in a):.2f}F  bias {st.mean(a):+.2f}F  MAE after per-city de-bias (in-sample, flattering) {st.mean(abs(x) for x in deb):.2f}F")
print('\n'.join(lines)); open('results_forecasts.txt', 'w').write('\n'.join(lines) + '\n')
