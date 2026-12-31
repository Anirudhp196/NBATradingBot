# Injury news against Kalshi's NBA prices: plan (written 2026-12-30 ~19:00 ET, before any price was looked at)

Owner's request 2026-12-30 ("can you start both of these to see if they are profitable"), after a video arguing that
fast injury news is an edge. Reads only: the NBA's public injury reports, ESPN's public injury feed, Kalshi's public
market history. No key, no order, nothing that costs money.

## Question

When an NBA player's status changes on game day, has Kalshi already moved its game prices by the time the news is
public on free sources? If part of the move comes after, buying right after the news is a paper trade with an edge.

## Facts that fix the design (checked before writing this)

- The NBA's official injury report is a PDF posted every 15 minutes around the clock
  (`ak-static.cms.nba.com/referee/injury/Injury-Report_YYYY-MM-DD_HH_MMAM|PM.pdf`), each kept online, with an S3
  `Last-Modified` time (the 5:30 PM ET report of 2026-12-29 was posted 5:30:04 PM). So the whole season can be tested
  now, using `Last-Modified` as the moment the news was public on this source.
- Kalshi's player props settle "to a fair price" when a player is inactive or never takes the court
  (`rules_secondary`), so a ruled-out player's own props are not a sure thing. The markets tested are the game lines.
- ESPN's injury feed (`site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries`) keeps only each player's latest
  item, so it has no history: it is tested forward only, by a watcher started 2026-12-30.

## Events (fixed)

- From consecutive official reports: a player's status for a game changes between one report and the next one that
  lists his team (a team marked "NOT YET SUBMITTED" is skipped; its first submission is recorded as type `first`, not
  used in the main test). A player missing from a submitted team's list counts as playing.
- Groups: sits = Out, Doubtful; plays = Available, Probable, not listed; Q = Questionable.
- Types: `ruled out` (Q or plays → sits), `cleared` (Q or sits → plays), `doubt` (plays → Q).
- Only players averaging 24+ minutes in 5+ games before that date (ESPN box scores, `data/nba_box.json`), and only
  changes posted between 8 h before the scheduled tip and the tip.
- Time T = the `Last-Modified` of the first report showing the change. Forward events from ESPN: T = the time the
  watcher first saw the change.

## Prices (fixed)

- Kalshi `KXNBAGAME`, the player's team's market (YES = his team wins), 1-minute candles from T − 90 min to T + 60 min;
  the quote at t = the last candle ending at or before t; skipped if its spread is over 6¢. Signed toward the news:
  `ruled out` and `doubt` should lower his team's price, `cleared` raise it.
- Secondary: `KXNBASPREAD` at the strike nearest 50¢ at T − 60 min (his team covering), `KXNBATOTAL` nearest 50¢
  (over), Polymarket US game lines from the sports-lines recorder's `data/lines/moves_*.jsonl` (only from 2026-12-28).

## Measures (fixed)

1. Move before: mid(T) − mid(T − 60 min); move after: mid(T + 30 min) − mid(T); share before = before / (before +
   after) on events whose total move is 2+ points. Medians and means with 90% ranges resampling game days.
2. Timing: the minute of the largest one-minute change of the mid in T − 60 to T + 30, against T.
3. Paper buy: $10 on the side the news favours (`ruled out`: his team's NO at 1 − YES bid; `cleared`: YES at the ask),
   whole contracts, Kalshi fee 0.07·p·(1−p) a contract rounded up per order, at the quote 1 minute after T (a poller
   that saw the report within a minute) and 5 minutes after. Valued at Kalshi's mid 30 minutes later and at the result.
   Return and won vs priced with 90% ranges resampling game days.
4. Splits fixed now: by type, by the player's minutes (24–30, 30+), by how long before tip.

## What would count

An edge needs the move after T to exceed the spread plus the fee on average, with a 90% range above zero. The
expectation, said in advance: Kalshi will have moved before the official report (teams tell reporters first), so the
official report will show no edge; ESPN's feed may be a little earlier but is fed by the same reporters. Nothing is
tuned on these results, so there is no holdout to keep sealed; the forward ESPN events are a second, separate sample.
