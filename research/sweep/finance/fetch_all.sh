#!/bin/sh
# Sequential downloads for the finance sweep, in priority order (one process at a time, to share the Kalshi pace).
# Run from the project folder: sh research/sweep/finance/fetch_all.sh   (resumable: finished markets are skipped)
# fetch.py SERIES MODE [SPAN_MIN] [MIN_VOL] [ET close HOURS|all] [DAY_STEP];  fetch_multi.py DAYS SERIES...
PY=/Library/Frameworks/Python.framework/Versions/3.11/bin/python3
F=research/sweep/finance
L=$F/logs
mkdir -p $L
while pgrep -f "fetch.py KX" > /dev/null; do sleep 10; done
run() { $PY $F/fetch.py "$@" > $L/$1.log 2>&1; }
run KXGOLD15M 15m
run KXINXU close 75
$PY $F/fetch_multi.py 29 KXWTI15M KXSILVER15M KXEURUSD15M KXINX15M KXUSDJPY15M KXGBPUSD15M KXNATGAS15M KXCOPPER15M > $L/multi15m.log 2>&1
run KXINX close 130
run KXETHD close 75 1 17
run KXBTC close 75 1 17
run KXNASDAQ100U close 75 1 16
run KXSOLD close 75 1 17
run KXXRPD close 75 1 17
run KXWTI close 300
echo done > $L/ALL_DONE
