import json,urllib.request,ssl,certifi
CTX=ssl.create_default_context(cafile=certifi.where())
def get(url):
    req=urllib.request.Request(url,headers={'User-Agent':'research-client/1.0','Accept':'application/json'})
    return json.load(urllib.request.urlopen(req,timeout=30,context=CTX))
BASE='https://api.elections.kalshi.com/trade-api/v2'
def markets(ser,status='open'):
    ms=[];cur=''
    for _ in range(15):
        d=get(f'{BASE}/markets?series_ticker={ser}&status={status}&limit=1000'+(f'&cursor={cur}' if cur else ''))
        ms+=d.get('markets',[]);cur=d.get('cursor')
        if not cur: break
    return ms
