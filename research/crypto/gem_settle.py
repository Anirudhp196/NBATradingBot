"""Gemini against Kalshi on the same 15-minute crypto windows, from their public records (owner's question 2026-12-25:
is there arbitrage between them?). For every settled Kalshi window of the last DAYS days, the Gemini event closing at
the same minute: did they settle the same way, how far apart were their strikes and finals, and how much traded on
each (contracts). An "arbitrage" across the two (Up on one, Down on the other) wins or loses both legs whenever they
settle differently. Reads only; cached in research/crypto/gem_settle.json, so a rerun only fetches what is missing.
Run from the project folder: python3 research/crypto/gem_settle.py [DAYS]"""
import datetime as dt
import json
import os
import statistics as st
import sys
import time
import urllib.parse

sys.path.insert(0, ".")
from bot.net import get_json  # noqa: E402

DAYS = float(sys.argv[1]) if len(sys.argv) > 1 else 7
OUT = "research/crypto/gem_settle.json"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
COINS = {"btc": "KXBTC15M", "eth": "KXETH15M", "sol": "KXSOL15M", "xrp": "KXXRP15M"}
ts = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()

try:
    data = json.load(open(OUT))
except (OSError, ValueError):
    data = {}
cut = time.time() - DAYS * 86400
for coin, series in COINS.items():
    cursor, n = None, 0
    while True:
        q = {"series_ticker": series, "status": "settled", "limit": 1000}
        if cursor:
            q["cursor"] = cursor
        d = get_json(f"{KALSHI}/markets?" + urllib.parse.urlencode(q))
        ms = d.get("markets", [])
        for m in ms:
            close = ts(m["close_time"])
            if close < cut or m.get("result") not in ("yes", "no"):
                continue
            r = data.setdefault(m["ticker"], {"coin": coin, "close": close})
            r.update(k=m["result"], k_strike=m.get("floor_strike"),
                     k_final=float(m["expiration_value"]) if m.get("expiration_value") else None,
                     k_volume=float(m.get("volume_fp") or m.get("volume") or 0))
            n += 1
        cursor = d.get("cursor")
        if not ms or not cursor or min(ts(m["close_time"]) for m in ms) < cut:
            break
        time.sleep(0.4)
    print(coin, n, "Kalshi windows", flush=True)

todo = [tk for tk, r in data.items() if r.get("close", 0) >= cut and "g" not in r and not r.get("g_missing")]
print(len(todo), "Gemini events to fetch", flush=True)
for i, tk in enumerate(todo):
    r = data[tk]
    ev = f"{r['coin'].upper()}15M" + dt.datetime.fromtimestamp(r["close"], dt.timezone.utc).strftime("%y%m%d%H%M")
    try:
        e = get_json(f"https://api.gemini.com/v1/prediction-markets/events/{ev}", tries=2)
        c = (e.get("contracts") or [{}])[0]
        if c.get("resolutionSide") in ("yes", "no"):
            r.update(g=c["resolutionSide"], g_strike=float((c.get("strike") or {}).get("value") or 0) or None,
                     g_final=float(c["settlementValue"]) if c.get("settlementValue") else None,
                     g_volume=float(e.get("volume") or c.get("volume") or 0))
        else:
            r["g_missing"] = "unsettled"
    except Exception as ex:
        r["g_missing"] = type(ex).__name__
    if i % 100 == 99:
        json.dump(data, open(OUT, "w"))
        print(i + 1, "fetched", flush=True)
    time.sleep(0.15)
json.dump(data, open(OUT, "w"))

rows = [r for r in data.values() if r.get("close", 0) >= cut and r.get("k") and r.get("g")]
print(f"\n{len(rows)} windows on both, last {DAYS:g} days (Gemini missing for "
      f"{sum(1 for r in data.values() if r.get('close', 0) >= cut and r.get('g_missing'))})")
print("coin  windows  settled differently  strikes apart (median, bp)  finals apart (median, bp)  "
      "contracts traded per window, median: Kalshi  Gemini")
for coin in COINS:
    rs = [r for r in rows if r["coin"] == coin]
    if not rs:
        continue
    diff = [r for r in rs if r["k"] != r["g"]]
    sk = [abs(r["k_strike"] - r["g_strike"]) / r["k_strike"] * 1e4 for r in rs if r.get("k_strike") and r.get("g_strike")]
    fk = [abs(r["k_final"] - r["g_final"]) / r["k_final"] * 1e4 for r in rs if r.get("k_final") and r.get("g_final")]
    print(f"{coin.upper():4}  {len(rs):7}  {len(diff):5} ({100 * len(diff) / len(rs):.1f}%)          {st.median(sk) if sk else 0:8.2f}"
          f"                      {st.median(fk) if fk else 0:8.2f}                   {st.median(r['k_volume'] for r in rs):10.0f}"
          f"  {st.median(r.get('g_volume') or 0 for r in rs):6.0f}")
diff = [r for r in rows if r["k"] != r["g"]]
if diff:
    mv = [abs(r["k_final"] - r["k_strike"]) / r["k_strike"] * 1e4 for r in diff if r.get("k_final") and r.get("k_strike")]
    print(f"where they differed, the coin had moved a median {st.median(mv):.2f} bp from its start on Kalshi's index")
    allmv = sorted(abs(r["k_final"] - r["k_strike"]) / r["k_strike"] * 1e4 for r in rows if r.get("k_final") and r.get("k_strike"))
    print(f"(all windows: median move {st.median(allmv):.1f} bp; under 1 bp in {sum(m < 1 for m in allmv) / len(allmv):.1%})")

# where the risk sits: by how far the coin ended from Kalshi's strike, and why each pair of results differed
buckets = [(0, 0.5), (0.5, 1), (1, 2), (2, 5), (5, 1e9)]
ok = [r for r in rows if r.get("k_final") and r.get("k_strike") and r.get("g_final") and r.get("g_strike")]
print("\nended this far from Kalshi's strike (bp):  windows  settled differently")
for lo, hi in buckets:
    rs = [r for r in ok if lo <= abs(r["k_final"] - r["k_strike"]) / r["k_strike"] * 1e4 < hi]
    d = sum(r["k"] != r["g"] for r in rs)
    print(f"  {lo:>3}-{hi if hi < 1e9 else '':<5}                          {len(rs):6}  {d:4} ({100 * d / len(rs) if rs else 0:.1f}%)")
why = {"strikes": 0, "finals": 0}
for r in ok:
    if r["k"] != r["g"]:
        k_with_g_strike = "yes" if r["k_final"] >= r["g_strike"] else "no"     # Kalshi's final against Gemini's strike
        why["strikes" if k_with_g_strike == r["g"] else "finals"] += 1
print(f"differed because of the strikes (Kalshi's final against Gemini's strike gives Gemini's result): {why['strikes']}; "
      f"because the two indexes' finals differed: {why['finals']}")
fd = [abs(r["k_final"] - r["g_final"]) / r["k_final"] * 1e4 for r in ok]
print(f"finals apart, all windows: median {st.median(fd):.2f} bp, 90th percentile {sorted(fd)[int(0.9 * len(fd))]:.2f} bp")
