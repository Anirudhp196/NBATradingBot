"""Step 3: NBM-based bracket probabilities vs the Kalshi price, out of sample; and the late-day window.
Model A: high ~ Normal(NBM TXN + city bias, sigma); bias = shrunk mean error of that city over its last
30 known days (sum/(n+10)); sigma = pooled RMS of de-biased errors at that quote time over all known days.
Model B: same bias, sigma = k * XND (NBM's own spread), k fitted the same way.
'Known' = dates at least 2 days before the target date.  The first 15 dates are training only.
-> results_model.txt"""
import json, math, random, collections, statistics as stt, datetime as dt, sys
sys.path.insert(0, '.')
from common import roi_ci, fmt, two_sided, fee

R = json.load(open('rows.json'))
OBS = json.load(open('obs_runmax.json'))
OBS5 = json.load(open('obs5_runmax.json'))
OUT = []
random.seed(3)


def P(*a):
    s = ' '.join(str(x) for x in a); print(s); OUT.append(s)


Phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))
D = lambda s: dt.date.fromisoformat(s)
for r in R:
    r['out'] = r['settle'] if r['settle'] is not None else r['cli']

# one error per (series, date, label)
err = {}
for r in R:
    if r.get('nbm') is not None and r['out'] is not None:
        err[(r['series'], r['date'], r['t'])] = (r['out'] - r['nbm'], r.get('xnd'))
alld = sorted(set(k[1] for k in err))
TEST_FROM = alld[15]
params = {}


def fit(series, date, lab):
    key = (series, date, lab)
    if key in params:
        return params[key]
    cut = str(D(date) - dt.timedelta(days=2))
    tr = [(k, v) for k, v in err.items() if k[2] == lab and k[1] <= cut]
    bycity = collections.defaultdict(list)
    for (s, d, _), (e, x) in sorted(tr, key=lambda kv: kv[0][1]):
        bycity[s].append((e, x))
    bias = {s: sum(e for e, _ in v[-30:]) / (len(v[-30:]) + 10) for s, v in bycity.items()}
    res = [(e - bias[s], x) for s, v in bycity.items() for e, x in v]
    sig = math.sqrt(sum(e * e for e, _ in res) / len(res)) if res else 3.0
    rx = [(e / x) ** 2 for e, x in res if x]
    k = math.sqrt(sum(rx) / len(rx)) if rx else 1.5
    params[key] = (bias.get(series, 0.0), max(sig, 0.8), k)
    return params[key]


def prob(r, model):
    b, sig, k = fit(r['series'], r['date'], r['t'])
    mu = r['nbm'] + b
    s = sig if model == 'A' else max(0.8, k * (r['xnd'] or 1.5))
    return Phi((r['hi'] - mu) / s) - Phi((r['lo'] - mu) / s)


test = [r for r in R if r.get('nbm') is not None and r['date'] >= TEST_FROM and r['out'] is not None]
P(f"Model test rows {len(test)}, dates {TEST_FROM} to {max(r['date'] for r in test)}")

# NBM accuracy by quote time
P('\n== NBM daytime max vs settled high (all dates) ==')
for lab in ['D-1 11:00', 'D-1 20:00', 'D 08:00', 'D 12:00']:
    es = [v[0] for k, v in err.items() if k[2] == lab]
    xs = [v[1] for k, v in err.items() if k[2] == lab and v[1]]
    P(f"  {lab}: n={len(es)} mean error {stt.mean(es):+.2f}F, MAE {stt.mean(abs(e) for e in es):.2f}F, RMS {math.sqrt(stt.mean(e*e for e in es)):.2f}F,"
      f" exact {sum(e == 0 for e in es)/len(es):.0%}, |e|<=1 {sum(abs(e) <= 1 for e in es)/len(es):.0%}, median XND {stt.median(xs):.1f}")
    pc = collections.defaultdict(list)
    for k, v in err.items():
        if k[2] == lab:
            pc[k[0]].append(v[0])
    P('     by city MAE/bias: ' + ', '.join(f"{s.replace('KXHIGH','')} {stt.mean(abs(e) for e in v):.1f}/{stt.mean(v):+.1f}" for s, v in sorted(pc.items())))
P('  fitted sigma (model A) / k (model B) on the last date: ' + ', '.join(
    f"{lab} {fit('KXHIGHNY', alld[-1], lab)[1]:.2f}F/{fit('KXHIGHNY', alld[-1], lab)[2]:.2f}" for lab in ['D-1 11:00', 'D-1 20:00', 'D 08:00', 'D 12:00']))

# Favourite bracket: market vs NBM
P('\n== Which bracket wins: market favourite vs the bracket holding NBM+bias ==')
for lab in ['D-1 11:00', 'D-1 20:00', 'D 08:00', 'D 12:00']:
    ev = collections.defaultdict(list)
    for r in test:
        if r['t'] == lab and r['bid'] is not None and r['ask'] is not None:
            ev[(r['series'], r['date'])].append(r)
    mk = nb = n = 0; agree = 0; fav_px = []
    for k, rs in ev.items():
        if len(rs) < 5:
            continue
        n += 1
        f = max(rs, key=lambda r: (r['bid'] + r['ask']) / 2)
        mk += f['y']; fav_px.append((f['bid'] + f['ask']) / 2)
        b, _, _ = fit(rs[0]['series'], rs[0]['date'], lab)
        mu = rs[0]['nbm'] + b
        g = [r for r in rs if r['lo'] < mu <= r['hi']]
        if g:
            nb += g[0]['y']; agree += g[0]['ticker'] == f['ticker']
    P(f"  {lab}: city-days {n}: market favourite won {mk/n:.0%} (avg mid {stt.mean(fav_px)*100:.0f}c); NBM bracket won {nb/n:.0%}; same bracket {agree/n:.0%}")

# Probability scores on two-sided quotes
P('\n== Brier score on brackets with two-sided quotes (spread <= 6c), lower is better ==')
for lab in ['D-1 11:00', 'D-1 20:00', 'D 08:00', 'D 12:00']:
    rs = [r for r in test if r['t'] == lab and two_sided(r)]
    bm = stt.mean(((r['bid'] + r['ask']) / 2 - r['y']) ** 2 for r in rs)
    ba = stt.mean((prob(r, 'A') - r['y']) ** 2 for r in rs)
    bb = stt.mean((prob(r, 'B') - r['y']) ** 2 for r in rs)
    bl = stt.mean((0.5 * (r['bid'] + r['ask']) / 2 + 0.5 * prob(r, 'A') - r['y']) ** 2 for r in rs)
    P(f"  {lab}: n={len(rs)} market mid {bm:.4f}  model A {ba:.4f}  model B {bb:.4f}  50/50 blend {bl:.4f}")

# Trading on model - price
P('\n== Buy where model - price - fee >= margin (taker at the ask; maker = resting bid at the best bid, definite fills only) ==')
for model in ['A', 'B']:
    for lab in ['D-1 11:00', 'D-1 20:00', 'D 08:00', 'D 12:00']:
        rs = [r for r in test if r['t'] == lab]
        for m in [0.03, 0.05, 0.10]:
            tk, mk = [], []
            for r in rs:
                p = prob(r, model)
                if r['ask'] is not None and 0.02 <= r['ask'] <= 0.98 and p - r['ask'] - fee(r['ask']) >= m:
                    tk.append((r['date'], r['ask'] + fee(r['ask']), r['y']))
                if r['bid'] is not None and 0.02 <= 1 - r['bid'] <= 0.98 and (1 - p) - (1 - r['bid']) - fee(1 - r['bid']) >= m:
                    c = 1 - r['bid']; tk.append((r['date'], c + fee(c), 1 - r['y']))
                if r['bid'] and 0.02 <= r['bid'] <= 0.98 and p - r['bid'] >= m and r['yfill_strict']:
                    mk.append((r['date'], r['bid'], r['y']))
                if r['ask'] and r['ask'] < 1 and 0.02 <= 1 - r['ask'] <= 0.98 and (1 - p) - (1 - r['ask']) >= m and r['nfill_strict']:
                    mk.append((r['date'], 1 - r['ask'], 1 - r['y']))
            P(f"  model {model} {lab} margin {m:.2f}: taker {fmt(roi_ci(tk, 400))} | maker {fmt(roi_ci(mk, 400))}")

# Late-day window
hmap = {'D 12:00': '12', 'D 16:00': '16', 'D 19:00': '19', 'D 21:00': '20'}
for src_name, SRC in [('METARs (hourly + specials + 6-h max groups)', OBS), ('ASOS 1-minute data sampled every 5 min (IEM archive; days with data only)', OBS5)]:
  P(f'\n== Late day: brackets vs the running max from {src_name} ==')
  for lab, h in hmap.items():
      cats = collections.defaultdict(list)
      for r in R:
          if r['t'] != lab or r['bid'] is None or r['ask'] is None:
              continue
          rm = SRC.get(r['series'], {}).get(r['date'], {}).get('runmax', {}).get(h)
          if rm is None:
              continue
          if r['hi'] < rm:
              c = 'dead (top below running max)'
          elif r['lo'] < rm <= r['hi']:
              c = 'holds running max'
          elif r['lo'] < rm + 1 <= r['hi']:
              c = 'next one up'
          else:
              c = 'higher'
          cats[c].append(r)
      P(f"  {lab} (obs through {h}:00 local):")
      for c, rs in cats.items():
          mids = [(r['bid'] + r['ask']) / 2 for r in rs]
          yb = [r for r in rs if r['bid'] > 0]
          line = f"    {c:30s} n={len(rs):4d} YES won {sum(r['y'] for r in rs)/len(rs):6.1%}  avg mid {stt.mean(mids)*100:5.1f}c"
          if c.startswith('dead'):
              tr = [(r['date'], (1 - r['bid']) + fee(1 - r['bid']), 1 - r['y']) for r in yb]
              line += f"  with a YES bid > 0: n={len(yb)}; buying NO at 1-bid {fmt(roi_ci(tr, 400))}"
          else:
              tr = [(r['date'], r['ask'] + fee(r['ask']), r['y']) for r in rs if 0.02 <= r['ask'] <= 0.98]
              tn = [(r['date'], (1 - r['bid']) + fee(1 - r['bid']), 1 - r['y']) for r in rs if 0.02 <= 1 - r['bid'] <= 0.98]
              line += f"  YES taker {fmt(roi_ci(tr, 400))}  NO taker {fmt(roi_ci(tn, 400))}"
          P(line)

open('results_model.txt', 'w').write('\n'.join(OUT) + '\n')
