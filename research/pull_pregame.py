import json,time,urllib.parse,datetime as dt,collections,sys
from kget import *
ser=sys.argv[1]
ms=json.load(open(f'{ser}_settled.json'))
def ts(s): return int(dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp())
groups=collections.defaultdict(list)
for m in ms:
    if m.get('result') not in ('yes','no'): continue
    exp=ts(m['expected_expiration_time']); tip=exp-3*3600
    if ts(m['open_time'])>tip-3600: continue   # must be listed at least 1h before tip
    groups[tip].append(m['ticker'])
out={};calls=0;fails=0
for tip,tks in sorted(groups.items()):
    for i in range(0,len(tks),100):
        chunk=tks[i:i+100]
        url=BASE+f"/markets/candlesticks?market_tickers={urllib.parse.quote(','.join(chunk))}&start_ts={tip-3*3600}&end_ts={tip}&period_interval=60"
        for attempt in range(4):
            try:
                d=get(url);calls+=1;break
            except Exception as e:
                fails+=1;time.sleep(3+3*attempt);d=None
        if not d: continue
        for mk in d.get('markets',[]):
            cs=[c for c in mk['candlesticks'] if c['end_period_ts']<=tip]
            if not cs: continue
            c=cs[-1]
            out[mk['market_ticker']]=dict(bid=c['yes_bid'].get('close_dollars'),ask=c['yes_ask'].get('close_dollars'),end=c['end_period_ts'],tip=tip)
        time.sleep(0.35)
json.dump(out,open(f'{ser}_pregame.json','w'))
print(ser,'calls',calls,'fails',fails,'markets with pregame quote',len(out),'of',sum(len(v) for v in groups.values()))
