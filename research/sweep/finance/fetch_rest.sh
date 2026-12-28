#!/bin/sh
# Second download queue of the finance sweep (after fetch_all.sh's first five steps): one hourly close a day for the
# crypto series, fetched by event ticker; Nasdaq-100 hourly at 12:00 and 16:00 ET; WTI daily with 5 hours of candles.
PY=/Library/Frameworks/Python.framework/Versions/3.11/bin/python3
F=research/sweep/finance
L=$F/logs
$PY $F/fetch_events.py KXETHD 17 2026-10-30 2026-12-25 > $L/KXETHD.log 2>&1
$PY $F/fetch_events.py KXBTC 17 2026-10-30 2026-12-25 > $L/KXBTC.log 2>&1
$PY $F/fetch.py KXNASDAQ100U close 75 1 12,16 > $L/KXNASDAQ100U.log 2>&1
$PY $F/fetch.py KXWTI close 300 > $L/KXWTI.log 2>&1
$PY $F/fetch_events.py KXSOLD 17 2026-10-30 2026-12-25 > $L/KXSOLD.log 2>&1
$PY $F/fetch_events.py KXXRPD 17 2026-10-30 2026-12-25 > $L/KXXRPD.log 2>&1
echo done > $L/REST_DONE
