"""Compare the first and last data/open_snapshot_*.json: for markets matched to Pinnacle in both,
did the Kalshi-Pinnacle gap close, and which side moved?"""
import sys, os, json, glob, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tk import DATA

fs = sorted(glob.glob(os.path.join(DATA, 'open_snapshot_*.json')))
a, b = json.load(open(fs[0])), json.load(open(fs[-1]))
A = {r['ticker']: r for r in a['matched']}
B = {r['ticker']: r for r in b['matched']}
both = [t for t in A if t in B and not B[t]['live']]
print(f"{os.path.basename(fs[0])} -> {os.path.basename(fs[-1])}: {len(both)} markets matched in both, not live")
if both:
    g0 = [A[t]['kal_mid'] - A[t]['pin_fair'] for t in both]
    g1 = [B[t]['kal_mid'] - B[t]['pin_fair'] for t in both]
    dk = [B[t]['kal_mid'] - A[t]['kal_mid'] for t in both]
    dp = [B[t]['pin_fair'] - A[t]['pin_fair'] for t in both]
    print(f"  mean |gap| {st.mean(abs(x) for x in g0)*100:.2f}c -> {st.mean(abs(x) for x in g1)*100:.2f}c; mean |Kalshi move| {st.mean(abs(x) for x in dk)*100:.2f}c, mean |Pinnacle move| {st.mean(abs(x) for x in dp)*100:.2f}c")
    big = [t for t in both if abs(A[t]['kal_mid'] - A[t]['pin_fair']) >= 0.015]
    for t in big:
        print(f"    {A[t]['player'][:22]:22} gap {(A[t]['kal_mid']-A[t]['pin_fair'])*100:+.1f}c -> {(B[t]['kal_mid']-B[t]['pin_fair'])*100:+.1f}c  (Kalshi {A[t]['kal_mid']:.3f}->{B[t]['kal_mid']:.3f}, Pinnacle {A[t]['pin_fair']:.3f}->{B[t]['pin_fair']:.3f})")
    if big:
        tow = sum(1 for t in big if abs(B[t]['kal_mid'] - B[t]['pin_fair']) < abs(A[t]['kal_mid'] - A[t]['pin_fair']))
        kmv = sum(abs(B[t]['kal_mid'] - A[t]['kal_mid']) for t in big)
        pmv = sum(abs(B[t]['pin_fair'] - A[t]['pin_fair']) for t in big)
        print(f"  gaps >= 1.5c: {len(big)}; narrowed in {tow}; total Kalshi move {kmv*100:.1f}c vs Pinnacle move {pmv*100:.1f}c")
