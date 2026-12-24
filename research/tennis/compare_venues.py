"""Spot check on the latest data/open_snapshot_*.json: Kalshi vs Pinnacle (de-vigged) for matched ITF
markets, Kalshi depth at the touch, and Polymarket US ITF books for the same not-yet-started matches.
Writes data/venues_{snapshot ts}.json."""
import sys, os, json, glob, re, unicodedata, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tk import get, PMUS, DATA


def fee(p, k):
    return k * p * (1 - p)


def last(name):
    w = re.sub(r'[^a-z ]', ' ', unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()).split()
    return w[-1] if w else ''


snap_path = sorted(glob.glob(os.path.join(DATA, 'open_snapshot_*.json')))[-1]
snap = json.load(open(snap_path))
rows = snap['matched']
print(f"snapshot {os.path.basename(snap_path)}: {len(rows)} Kalshi markets matched to Pinnacle ({len(rows)//2} matches)")
d = [r['kal_mid'] - r['pin_fair'] for r in rows]
print(f"  Kalshi mid - Pinnacle no-vig: mean {st.mean(d)*100:+.2f}c, mean |diff| {st.mean(abs(x) for x in d)*100:.2f}c, max |diff| {max(abs(x) for x in d)*100:.1f}c")
print(f"  Pinnacle overround median {st.median(r['pin_overround'] for r in rows)*100:.1f}%, max stake ${min(r['pin_limit'] for r in rows)}-{max(r['pin_limit'] for r in rows)}")
take = [r for r in rows if r['pin_fair'] - r['kal_ask'] - fee(r['kal_ask'], 0.07) > 0]
take2 = [r for r in rows if r['pin_fair'] - r['kal_ask'] - fee(r['kal_ask'], 0.07) >= 0.02]
print(f"  Kalshi YES ask below Pinnacle fair after taker fee: {len(take)} of {len(rows)}; by >= 2c: {len(take2)}")
for r in take:
    print(f"    {r['player'][:24]:24} ask {r['kal_ask']:.2f} (size {r['ask_size']:.0f})  Pinnacle fair {r['pin_fair']:.3f}  edge after fee {(r['pin_fair']-r['kal_ask']-fee(r['kal_ask'],0.07))*100:+.1f}c")
mk = [r for r in rows if r['pin_fair'] - r['kal_bid'] >= 0.02]
print(f"  Kalshi YES bid >= 2c below Pinnacle fair (a resting bid there would be 'cheap' if filled): {len(mk)} of {len(rows)}")

# Kalshi depth at the touch (all open markets in the snapshot)
dep = []
for k in snap['kalshi']:
    b = k.get('book') or {}
    nob = b.get('no_dollars') or []
    yb = b.get('yes_dollars') or []
    if not nob or not yb:
        continue
    best_no = max(float(p) for p, q in nob)
    ask = round(1 - best_no, 2)
    at = sum(float(q) for p, q in nob if abs(float(p) - best_no) < 1e-9)
    w3 = sum(float(q) * (1 - float(p)) for p, q in nob if float(p) >= best_no - 0.03 + 1e-9)
    dep.append((at * ask, w3))
if dep:
    print(f"  Kalshi YES ask depth over {len(dep)} open markets: $ at best ask median {st.median(x for x,_ in dep):,.0f}; $ within 3c of best ask median {st.median(y for _,y in dep):,.0f}")

# Polymarket US: same matches, not started
pm = []
kal_by = {}
for k in snap['kalshi']:
    kal_by.setdefault(last(k['player']), []).append(k)
for lg in ['itfme', 'itfwo']:
    ev = get(f"{PMUS}/v2/leagues/{lg}/events?limit=50", ttl=600).get('events', [])
    for e in ev:
        if e.get('live') or e.get('ended'):
            continue
        for m in e.get('markets', []):
            if m.get('sportsMarketType') != 'tennis_match_winner':
                continue
            sides = m.get('marketSides') or []
            long_name = next((s['description'] for s in sides if s.get('long')), None)
            short_name = next((s['description'] for s in sides if not s.get('long')), None)
            try:
                bbo = get(f"{PMUS}/v1/markets/{m['slug']}/bbo", ttl=300, gap=0.25)['marketData']
                book = get(f"{PMUS}/v1/markets/{m['slug']}/book", ttl=300, gap=0.25)['marketData']
            except Exception as ex:
                continue
            bid = float((bbo.get('bestBid') or {}).get('value') or 0)
            ask = float((bbo.get('bestAsk') or {}).get('value') or 0)
            offers = sorted(((float(o['px']['value']), float(o['qty'])) for o in book.get('offers', [])), key=lambda x: x[0])
            # cost of 25 contracts from the offers
            need, cost = 25.0, 0.0
            for p, q in offers:
                t = min(q, need); cost += t * p; need -= t
                if need <= 0:
                    break
            vwap25 = cost / 25 if need <= 0 else None
            ks = [k for k in kal_by.get(last(long_name or ''), []) if last(k['opp'] or '') == last(short_name or '')]
            pinr = [r for r in rows if ks and r['ticker'] == ks[0]['ticker']]
            pm.append(dict(slug=m['slug'], player=long_name, start=e.get('startTime'), pm_bid=bid, pm_ask=ask, pm_vwap25=vwap25,
                           pm_shares_traded=float(bbo.get('sharesTraded') or 0),
                           kal_bid=ks[0]['bid'] if ks else None, kal_ask=ks[0]['ask'] if ks else None,
                           pin_fair=pinr[0]['pin_fair'] if pinr else None))
both = [p for p in pm if p['kal_ask'] is not None and p['pm_ask'] and p['pm_bid']]
print(f"Polymarket US ITF moneylines not yet started: {len(pm)}; matched to Kalshi: {len(both)}")
if both:
    da = [p['pm_ask'] - p['kal_ask'] for p in both]
    sp = [p['pm_ask'] - p['pm_bid'] for p in both]
    v = [p['pm_vwap25'] - p['kal_ask'] for p in both if p['pm_vwap25']]
    print(f"  PM spread median {st.median(sp)*100:.0f}c; PM ask - Kalshi ask: median {st.median(da)*100:+.0f}c (cheaper on PM {sum(x<0 for x in da)}, dearer {sum(x>0 for x in da)}); 25-contract VWAP - Kalshi ask median {st.median(v)*100 if v else float('nan'):+.1f}c")
    for p in both[:40]:
        print(f"    {p['start'][5:16]} {p['player'][:22]:22} PM {p['pm_bid']:.2f}/{p['pm_ask']:.2f} vwap25 {p['pm_vwap25'] or 0:.3f} traded {p['pm_shares_traded']:,.0f} | Kalshi {p['kal_bid']:.2f}/{p['kal_ask']:.2f} | Pin {p['pin_fair'] if p['pin_fair'] is not None else '-'}")
json.dump(dict(snapshot=os.path.basename(snap_path), pinnacle_matched=rows, polymarket=pm),
          open(os.path.join(DATA, 'venues_' + os.path.basename(snap_path).replace('open_snapshot_', '')), 'w'))
