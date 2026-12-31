# Injury news against Kalshi's NBA game prices: results (2026-12-30)

Plan fixed before any price was looked at: `PLAN.md`. Reads only; nothing costs money.

## Data

- Every official NBA injury report of the season, one every 15 minutes from 2026-10-19 to 2026-12-30 20:15 ET:
  6,955 posted (39 slots missing), parsed with 9 unread lines in all (`pull_reports.py`, `report.py`). A report goes
  up a median 4 s after its slot (99th percentile 12 s; 6 were over a minute late), by S3's `Last-Modified`.
- 6,010 status changes (`events.py`); 402 in the test (players averaging 24+ minutes in 5+ games, posted 0–8 h
  before tip): 171 ruled out, 181 cleared, 50 newly questionable. 397 had Kalshi `KXNBAGAME` quotes at T − 60 min, T
  and T + 30 min (53 game days).

## Pre-registered measures (`analyze.py`, output `data/analyze.log`)

| | Ruled out (167) | Cleared (181) | Newly questionable (49) |
|---|---|---|---|
| Move toward the news, hour before the report | +1.1 pts [+0.7, +1.5] | +1.0 [+0.7, +1.4] | +0.3 [−0.2, +0.7] |
| Move in the 30 min after | +1.3 [+0.9, +1.8] | +0.9 [+0.4, +1.7] | +2.1 [+1.5, +2.7] |
| Move in the 5 min after | +1.3 | +0.9 | +1.9 |
| Control, T − 90 to T − 60 min | +0.0 | −0.0 | +0.1 |
| Buy the news side 1 min after, valued at Kalshi's mid 30 min later | −4.3% [−4.9, −3.7] | −4.0% [−4.3, −3.6] | (not in the plan) |
| Same, at the result | −6.0% [−20, +9]; won 87 vs priced 87.6 | −2.8% [−20, +15]; won 98 vs 97.0 | |

Medians of every move are 0: most reports tell the market nothing new. The move after the report is all inside the
first few minutes, so a buy one minute later pays the spread and fee and gets nothing more. Splits: 30+ minute players
ruled out moved most (+1.5 before, +1.8 after; buy −3.8% at the mid); by hours before tip every buy was −4.1 to
−4.6% at the mid. The results-based returns (e.g. +14% for 3–8 h before tip, −26% for 1–3 h) swing with luck; the
won-vs-priced counts match the prices.

## Closer look, found after looking (`timing.py`, trade prints to the microsecond)

The largest one-minute move often fell in the minute the report was posted, so the seconds were checked:

- Every test event (`--all`, 337 with a trade): buying the news side at the first trade on that side x seconds after
  posting, against Kalshi's mid 5 min later, after the fee: +0 s −0.9 pts (positive in 55 of 337), +2 s −1.1,
  +5 s −1.2, +10 s −1.3, +30 s −1.5, +60 s −1.7. Negative at every speed, even at the first trade after posting.
- Only the 92 events whose mid did move 2+ pts (a selection no rule can make in advance): the price was halfway to
  its new level before the report in 34, within 5 s in 14 (median 3.3 s after posting; ruled out 0.8 s); buying at
  +5 s +0.5 pts, +10 s +0.2, +30 s −0.8. So even knowing which reports matter, the move is mostly gone within seconds.

## Polymarket US next to Kalshi (`pm_check.py`, sports-lines recorder's books since 2026-12-28)

18 test events, 3 with a 2+ pt Kalshi move. Mean move toward the news from T − 60 s, Kalshi | Polymarket: +10 s
+0.14 | +0.14, +60 s +0.39 | +0.38, +5 min +0.72 | +0.46. No sign of Polymarket trailing by minutes; too few events.

## Conclusion

No edge from the official injury report: Kalshi has the news before it is posted, or reacts within seconds of it,
and buying after it loses about the spread plus the fee. The ESPN feed (`watch.py`, forward from 2026-12-30 19:57
ET) is the remaining check: if ESPN shows changes minutes before the report, the same measures run from ESPN's time
(`forward_report.py`). Expectation: ESPN repeats reporters' posts, which the market has already seen.
