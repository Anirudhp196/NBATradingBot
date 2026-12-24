"""Rough liquidity of other niche-sport match series on Kalshi: settled markets in the last 30 days
(count, median volume) and open markets (count, median spread). One or two pages per series."""
import sys, os, json, time, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tk import get, KALSHI, DATA

SER = {'Table tennis': ['KXTTELITEMATCH', 'KXTTSTARMATCH', 'KXLIGAPROMATCH', 'KXTABLETENNISMATCH', 'KXWTTMATCH'],
       'Esports': ['KXCS2GAME', 'KXLOLGAME', 'KXVALORANTGAME', 'KXDOTA2GAME', 'KXCODGAME'],
       'MMA/boxing': ['KXUFCFIGHT', 'KXMMAFIGHT', 'KXBOXINGFIGHT'],
       'Darts': ['KXDARTSMATCH'], 'Cricket': ['KXT20MATCH', 'KXBBLMATCH', 'KXCRICKETT20IMATCH', 'KXODIMATCH'],
       'Golf H2H': ['KXPGAH2H', 'KXGOLFH2H'], 'Chess': ['KXCHESSGAME'],
       'Hockey (non-NHL)': ['KXKHLGAME', 'KXSHLGAME', 'KXDELGAME'],
       'Soccer (lower)': ['KXEFLL2GAME', 'KXKLEAGUEGAME', 'KXSUPERLIGGAME'],
       'Volleyball': ['KXVOLLEYBALLMATCH'], 'Squash/padel': ['KXSQUASHMATCH', 'KXPPLMATCH']}
since = int(time.time()) - 30 * 86400
rows = []
for sport, ss in SER.items():
    for s in ss:
        try:
            st_ = get(f"{KALSHI}/markets?series_ticker={s}&status=settled&limit=1000&min_close_ts={since}", ttl=6 * 3600).get('markets', [])
            op = get(f"{KALSHI}/markets?series_ticker={s}&status=open&limit=1000", ttl=1800).get('markets', [])
        except Exception as e:
            print(s, 'ERR', e)
            continue
        vols = [float(m.get('volume_fp') or 0) for m in st_]
        sp = [float(m['yes_ask_dollars']) - float(m['yes_bid_dollars']) for m in op
              if 0 < float(m['yes_bid_dollars'] or 0) < float(m['yes_ask_dollars'] or 1) < 1]
        r = dict(sport=sport, series=s, settled_30d=len(st_), median_volume=round(st.median(vols)) if vols else None,
                 open=len(op), median_open_spread_c=round(st.median(sp) * 100, 1) if sp else None)
        rows.append(r)
        print(f"{sport:17} {s:20} settled/30d {len(st_):5}  median vol {r['median_volume']}  open {len(op):4}  median spread {r['median_open_spread_c']}c", flush=True)
json.dump(rows, open(os.path.join(DATA, 'niche_inventory.json'), 'w'), indent=0)
for f in os.listdir(os.path.join(DATA, 'cache')):
    p = os.path.join(DATA, 'cache', f)
    if os.path.getsize(p) > 300_000:
        os.remove(p)
