import json,sys,random,collections
ser=sys.argv[1]
ms={m['ticker']:m for m in json.load(open(f'{ser}_settled.json'))}
pg=json.load(open(f'{ser}_pregame.json'))
fee=lambda p:0.07*p*(1-p)
B=[]
for tk,q in pg.items():
    m=ms[tk]
    try: b=float(q['bid']);a=float(q['ask'])
    except: continue
    if not(0<b<a<1) or a-b>0.06: continue
    day=m['event_ticker'].split('-')[1][:7];y=1 if m['result']=='yes' else 0
    B.append(('YES taker',a,y,day));B.append(('NO taker',1-b,1-y,day))
    B.append(('YES maker@bid',b,y,day));B.append(('NO maker@1-ask',1-a,1-y,day))
days=sorted(set(x[3] for x in B))
edges=[(0.50,0.65),(0.65,0.75),(0.75,0.85),(0.85,0.92),(0.92,0.99)]
random.seed(11)
out=[]
for side in ['YES taker','NO taker','YES maker@bid','NO maker@1-ask']:
    tak='taker' in side
    byday=collections.defaultdict(list)
    for s,p,y,d in B:
        if s==side: byday[d].append((p,y))
    print('\n'+side+('  (pays 0.07*p*(1-p) fee)' if tak else '  (assumes every resting order fills and no fee: an upper bound)'))
    for lo,hi in edges:
        def roi(sample):
            s=[(p,y) for p,y in sample if lo<=p<hi]
            if not s: return None
            cost=sum(p+(fee(p) if tak else 0) for p,_ in s)
            return len(s),sum(p for p,_ in s)/len(s),sum(y for _,y in s)/len(s),(sum(y for _,y in s)-cost)/cost
        allr=[x for d in days for x in byday[d]]
        r=roi(allr)
        bs=[]
        for _ in range(500):
            samp=[x for d in random.choices(days,k=len(days)) for x in byday[d]]
            q=roi(samp)
            if q: bs.append(q[3])
        bs.sort()
        print(f"  price {lo:.2f}-{hi:.2f} n={r[0]:>5} avg px {r[1]:.3f} win {r[2]*100:5.1f}%  ROI {r[3]*100:+5.1f}%  95% CI [{bs[12]*100:+.1f}%, {bs[487]*100:+.1f}%]")
        out.append(dict(side=side,lo=lo,hi=hi,n=r[0],avg_price=round(r[1],4),win_rate=round(r[2],4),roi=round(r[3],4),ci_lo=round(bs[12],4),ci_hi=round(bs[487],4)))
json.dump(out,open(f'{ser}_calib_sides.json','w'),indent=1)
