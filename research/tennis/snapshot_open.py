"""Snapshot open Kalshi tennis match markets (+ order-book depth at the touch) and Pinnacle guest
tennis moneylines; match by player names and compare de-vigged Pinnacle with Kalshi.
Writes data/open_snapshot_{UTC timestamp}.json and prints a comparison."""
import sys, os, json, time, re, unicodedata
import datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tk import get, KALSHI, DATA

PIN = 'https://guest.api.arcadia.pinnacle.com/0.1'
SERIES = ['KXATPMATCH', 'KXWTAMATCH', 'KXATPCHALLENGERMATCH', 'KXWTACHALLENGERMATCH', 'KXITFMATCH',
          'KXITFWMATCH', 'KXUNITEDCUPMATCH', 'KXEXHIBITIONMEN', 'KXEXHIBITIONWOMEN', 'KXTENNISEXHIBITION',
          'KXSIXKINGSMATCH', 'KXDAVISCUPMATCH']


def norm(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z ]', ' ', s).split()


def key(name):
    w = norm(name)
    return w[-1] if w else ''


def american(p):
    return 1 + (p / 100 if p > 0 else 100 / -p)


def main():
    now = int(time.time())
    kal = []
    for ser in SERIES:
        d = get(f"{KALSHI}/markets?series_ticker={ser}&status=open&limit=1000", ttl=300)
        for m in d.get('markets', []):
            kal.append(dict(series=ser, ticker=m['ticker'], event=m['event_ticker'], player=m.get('yes_sub_title'),
                            opp=m.get('no_sub_title'), bid=float(m['yes_bid_dollars']), ask=float(m['yes_ask_dollars']),
                            bid_size=float(m.get('yes_bid_size_fp') or 0), ask_size=float(m.get('yes_ask_size_fp') or 0),
                            volume=float(m.get('volume_fp') or 0), occ=m.get('occurrence_datetime'),
                            where=(m.get('rules_primary') or '')[-90:]))
    byev = {}
    for k in kal:
        byev.setdefault(k['event'], []).append(k)
    for k in kal:
        others = [o['player'] for o in byev[k['event']] if o['ticker'] != k['ticker']]
        k['opp'] = others[0] if others else None
    print('Kalshi open tennis match markets:', len(kal), {s: sum(k['series'] == s for k in kal) for s in SERIES if any(k['series'] == s for k in kal)})
    # depth: full book for each open market (polite gap)
    for k in kal:
        try:
            ob = get(f"{KALSHI}/markets/{k['ticker']}/orderbook?depth=10", ttl=300, gap=0.4)
            book = ob.get('orderbook_fp') or ob.get('orderbook') or {}
            k['book'] = {s: book.get(s) for s in book}
        except Exception as e:
            k['book'] = {'error': str(e)}
    mu = get(f"{PIN}/sports/33/matchups?withSpecials=false&brandId=0", ttl=600)
    mk = get(f"{PIN}/sports/33/markets/straight?primaryOnly=false&withSpecials=false", ttl=600)
    ml = {m['matchupId']: m for m in mk if m.get('type') == 'moneyline' and m.get('period') == 0 and not m.get('isAlternate')}
    pin = []
    for u in mu:
        if u.get('parentId') or u['id'] not in ml:
            continue
        parts = {p['alignment']: p['name'] for p in u.get('participants', [])}
        pr = {p['designation']: p['price'] for p in ml[u['id']]['prices']}
        if 'home' not in pr or 'away' not in pr:
            continue
        ih, ia = 1 / american(pr['home']), 1 / american(pr['away'])
        pin.append(dict(id=u['id'], league=u['league']['name'], start=u.get('startTime'), home=parts.get('home'),
                        away=parts.get('away'), p_home=ih / (ih + ia), overround=ih + ia - 1,
                        limit=(ml[u['id']].get('limits') or [{}])[0].get('amount'), live=u.get('isLive')))
    print('Pinnacle tennis moneylines:', len(pin), sorted({p['league'] for p in pin}))
    rows = []
    for k in kal:
        for p in pin:
            a, b = key(p['home']), key(p['away'])
            if {key(k['player']), key(k['opp'] or '')} == {a, b}:
                fair = p['p_home'] if key(k['player']) == a else 1 - p['p_home']
                rows.append(dict(ticker=k['ticker'], player=k['player'], league=p['league'], start=p['start'],
                                 kal_bid=k['bid'], kal_ask=k['ask'], kal_mid=(k['bid'] + k['ask']) / 2,
                                 ask_size=k['ask_size'], bid_size=k['bid_size'], pin_fair=round(fair, 4),
                                 pin_overround=round(p['overround'], 4), pin_limit=p['limit'], live=p['live']))
    snap = dict(ts=now, kalshi=kal, pinnacle=pin, matched=rows)
    path = os.path.join(DATA, f"open_snapshot_{time.strftime('%Y%m%dT%H%MZ', time.gmtime(now))}.json")
    json.dump(snap, open(path, 'w'))
    print('matched Kalshi markets to Pinnacle:', len(rows), '->', path)
    for r in sorted(rows, key=lambda r: r['start']):
        d = r['kal_mid'] - r['pin_fair']
        print(f"{r['start'][5:16]} {r['league'][:26]:26} {r['player'][:22]:22} K {r['kal_bid']:.2f}/{r['kal_ask']:.2f} "
              f"(sz {r['bid_size']:.0f}/{r['ask_size']:.0f})  Pin fair {r['pin_fair']:.3f} (vig {r['pin_overround']*100:.1f}%, lim ${r['pin_limit']})  mid-fair {d*100:+.1f}  live={r['live']}")


if __name__ == '__main__':
    main()
