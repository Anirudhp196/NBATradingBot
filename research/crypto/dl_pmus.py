"""Polymarket US minute price history for the 15-minute crypto up/down markets (public, no key).
longPrice = cost to buy YES (Up), shortPrice = cost to buy NO (Down), sampled each minute from the book.
Usage: dl_pmus.py COIN START_DATE END_DATE   e.g. dl_pmus.py btc 2026-12-10 2026-12-24
-> data/pmus_{coin}15m.json {slug: {"start": ts, "end": ts, "hist": [[ts, long, short], ...], "ptb": priceToBeat, "settle": ...}}"""
import json, sys, os, datetime as dt
from cget import get

coin, a, b = sys.argv[1], sys.argv[2], sys.argv[3]
outp = f'data/pmus_{coin}15m.json'
out = json.load(open(outp)) if os.path.exists(outp) else {}
t = dt.datetime.fromisoformat(a).replace(tzinfo=dt.timezone.utc)
t1 = dt.datetime.fromisoformat(b).replace(tzinfo=dt.timezone.utc)
miss = 0
while t < t1:
    slug = f"cpc-{coin}-updown-15m-{t.strftime('%Y-%m-%d-%H%M').lower()}z"
    s = int(t.timestamp()); e = s + 900
    if slug not in out:
        try:
            d = get(f'https://gateway.polymarket.us/v1/price-history?symbol={slug}&timestamp.startTimestamp={s - 60}&timestamp.endTimestamp={e}&fidelity=1', gap=0.25)
            out[slug] = dict(start=s, end=e, hist=[[h['timestamp'], h.get('longPrice'), h.get('shortPrice')] for h in d.get('history', [])])
        except Exception as ex:
            miss += 1; out[slug] = dict(start=s, end=e, hist=[], err=str(ex)[:80])
    t += dt.timedelta(minutes=15)
json.dump(out, open(outp, 'w'))
print(coin, len(out), 'markets,', sum(1 for v in out.values() if v['hist']), 'with history, errors', miss)
