#!/bin/bash
# Rerun every analysis of the finance sweep from the downloaded data (no network for Kalshi; Coinbase 1-minute
# candles are fetched once by coinbase_1m.py). Run from the project folder: bash research/sweep/finance/analyze_all.sh
PY=/Library/Frameworks/Python.framework/Versions/3.11/bin/python3
F=research/sweep/finance
O=$F/out
mkdir -p $O
fifteen() {   # SERIES NAME
  [ -f $F/data/$1_c1.json.gz ] || return
  $PY $F/analyze.py $1 $2 15m 14,10,5,2 > /dev/null
  $PY $F/analyze.py $1 $2:1m 15m 14,10,5,2,1 > /dev/null
  $PY $F/late.py $1 $2 4,3,2,1 > $O/late_$1.txt
}
strike() {    # SERIES NAME HORIZONS [1m]
  [ -f $F/data/$1_c1.json.gz ] || return
  $PY $F/analyze.py $1 $2 strike $3 > /dev/null
  [ -n "$4" ] && $PY $F/analyze.py $1 $2:1m strike $3 > /dev/null
}
fifteen KXGOLD15M GOLD
fifteen KXWTI15M WTI
fifteen KXSILVER15M SILVER
fifteen KXEURUSD15M EURUSD
fifteen KXINX15M GSPC
fifteen KXUSDJPY15M USDJPY
fifteen KXGBPUSD15M GBPUSD
fifteen KXNATGAS15M NATGAS
fifteen KXCOPPER15M COPPER
strike KXINXU GSPC 60,30,15,5 1m
strike KXNASDAQ100U NDX 60,30,15,5 1m
strike KXINX GSPC 125,60,15,5 1m
strike KXETHD ETH 60,30,15,5 1m
strike KXBTC BTC 60,30,15,5 1m
strike KXSOLD SOL 60,30,15,5 1m
strike KXXRPD XRP 60,30,15,5 1m
strike KXWTI WTI 240,120,60,15 1m
$PY $F/scan.py > $O/SCAN.txt
