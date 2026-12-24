"""Step 1b: Polymarket US daily-high markets vs Kalshi, same date and bracket, live books.
python3 pmus_compare.py 2026-12-24   -> prints side by side, appends to pmus_snapshots.jsonl"""
import json, sys, time, datetime as dt
sys.path.insert(0, '.')
from wget_ import get, kalshi

G = 'https://gateway.polymarket.us'
PAIRS = {'nyc': 'KXHIGHNY', 'aus': 'KXHIGHAUS', 'mia': 'KXHIGHMIA', 'phl': 'KXHIGHPHIL', 'lax': 'KXHIGHLAX',
         'mdw': 'KXHIGHCHI', 'sea': 'KXHIGHTSEA', 'sfo': 'KXHIGHTSFO', 'atl': 'KXHIGHTATL', 'dsm': None}
MON = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()


def book(slug):
    b = get(f'{G}/v1/markets/{slug}/book', ttl=0)
    return b


def top(levels):
    out = []
    for l in levels or []:
        p = l.get('px', l.get('price'))
        p = float(p['value'] if isinstance(p, dict) else p)
        q = float(l.get('qty', l.get('quantity', l.get('size', 0))))
        out.append((p, q))
    return out


def main(day):
    D = dt.date.fromisoformat(day)
    kd = f'{D:%y}{MON[D.month-1]}{D:%d}'
    snap = {'ts': int(time.time()), 'day': day, 'rows': []}
    for code, ks in PAIRS.items():
        try:
            e = get(f'{G}/v1/events/slug/temp-{code}high-{day}', ttl=0)
        except Exception as ex:
            print(code, 'no event', ex); continue
        ev = e.get('event', e)
        km = {}
        if ks:
            for m in kalshi(f'/markets?event_ticker={ks}-{kd}&limit=50', ttl=0).get('markets', []):
                km[m['yes_sub_title'].replace('°', '')] = m
        print(f"\n{code} ({ks})  {ev.get('title')}  rules: {ev['markets'][0]['description'][:160]}")
        for m in sorted(ev.get('markets', []), key=lambda m: m.get('sortOrder', 0)):
            b = book(m['slug'])
            data = b.get('marketData', b)
            bids = sorted(top(data.get('bids')), key=lambda x: -x[0])
            asks = sorted(top(data.get('offers', data.get('asks'))), key=lambda x: x[0])
            k = km.get(m['title'].replace('°', '').replace('F', ''))
            kb = float(k['yes_bid_dollars']) if k else None; ka = float(k['yes_ask_dollars']) if k else None
            kbs = float(k['yes_bid_size_fp']) if k else None; kas = float(k['yes_ask_size_fp']) if k else None
            row = dict(code=code, title=m['title'], slug=m['slug'], pm_bid=bids[0] if bids else None,
                       pm_ask=asks[0] if asks else None, pm_bid_depth=sum(q for p, q in bids[:3]), pm_ask_depth=sum(q for p, q in asks[:3]),
                       k_ticker=k['ticker'] if k else None, k_bid=kb, k_ask=ka, k_bid_size=kbs, k_ask_size=kas, fee=m.get('feeCoefficient'))
            snap['rows'].append(row)
            print(f"  {m['title']:14s} PM {row['pm_bid']} / {row['pm_ask']}   Kalshi {kb} ({kbs}) / {ka} ({kas})")
    with open('pmus_snapshots.jsonl', 'a') as f:
        f.write(json.dumps(snap) + '\n')


if __name__ == '__main__':
    main(sys.argv[1])
