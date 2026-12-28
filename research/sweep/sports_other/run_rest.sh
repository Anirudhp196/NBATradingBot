#!/bin/sh
# Runs after the first quote fetch: the second group (totals, spreads, props, maps; 1 h only, <= 1,500 markets a
# series), milestones for older UFC cards and the World Cup, then the historical series (one candle call a market):
# UFC "goes the distance" first (an out-of-sample check of the Nov-Dec finding), then World Cup and futures, then WNBA.
cd "$(dirname "$0")/../../.."
PY=/Library/Frameworks/Python.framework/Versions/3.11/bin/python3
D=research/sweep/sports_other
while pgrep -f "sports_other/fetch_quotes.py" >/dev/null; do sleep 10; done
[ -s $D/data/quotes2.log ] && grep -q done $D/data/quotes2.log || \
  $PY $D/fetch_quotes.py 100000 $(cat $D/data/group2.txt) --cap 1500 --hz 1h > $D/data/quotes2.log 2>&1
$PY $D/milestones.py 2025-12-01 2026-11-02 mma_match > $D/data/milestones_mma.log 2>&1
$PY $D/milestones.py 2026-06-08 2026-07-21 soccer_tournament_multi_leg > $D/data/milestones_wc.log 2>&1
$PY $D/fetch_hist.py KXUFCDISTANCE > $D/data/hist0.log 2>&1
$PY $D/fetch_hist.py KXWCGAME KXMENWORLDCUP KXSB KXNBA KXNHL KXMLB KXMARMAD KXMASTERS KXUSOPEN KXTHEOPEN KXPGA \
    KXNFLMVP KXNBAMVP KXUCL KXBALLONDOR KXNBAWEST KXNBAEAST KXNFLNFCCHAMP KXNFLAFCCHAMP > $D/data/hist1.log 2>&1
$PY $D/fetch_hist.py KXWNBAGAME --every 3 > $D/data/hist2.log 2>&1
