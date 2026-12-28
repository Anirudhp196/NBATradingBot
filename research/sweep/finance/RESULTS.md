# Finance sweep: Kalshi's Financials, Commodities and non-15-minute crypto series (2026-12-25)

## Question

Is there money in Kalshi's index, FX, commodity and crypto price markets? The crypto 15-minute up/down windows were
measured earlier and are left out here. These markets behave like options, so three things were measured:

1. Price bands: sorted by the price of the side bought, does buying at the ask win more often than the price and fee
   imply? The same for resting bids, both as an upper bound and counted only when a later trade printed through them.
2. Does a simple volatility model built from the underlying's own recent free prices predict the result better than
   Kalshi's price on the same quotes (Brier score)? Does trading where they disagree pay?
3. Near-certain strikes: does the side priced 95-99 cents fail more often than its price says?

Reads only, public endpoints only, all through `research/sweep/common.py`. No orders, no keys.

## Data and dates

All settled markets of each series that traded at least once, from Kalshi's `/markets` (it keeps ~55 days), plus
1-minute candles near the close (`/markets/candlesticks`, batch). The request budget forced cuts; they are listed in
the "sample" column. Every sample falls in 2026-11-01 .. 2026-12-25.

| Series | What | Settles on | Sample | Horizons (min before close) | Free underlying |
|---|---|---|---|---|---|
| KXGOLD15M | gold up/down in 15 min | Pyth gold 1-min candle close | 3,451 windows, 47 days (11-01..12-24) | 14, 10, 5, 2 (+4, 3, 1) | Yahoo GC=F futures |
| KXWTI15M, KXSILVER15M, KXNATGAS15M, KXCOPPER15M | same, oil / silver / gas / copper | Pyth candles | 1,766-2,015 windows each, last 25-30 days (11-26..12-24) | same | CL=F, SI=F, NG=F, HG=F |
| KXEURUSD15M, KXUSDJPY15M, KXGBPUSD15M | FX up/down in 15 min | Pyth FX | 1,881 windows each, 25 days | same | Yahoo EURUSD=X, JPY=X, GBPUSD=X |
| KXINX15M | S&P 500 up/down in 15 min | the index | 476 windows, 20 days | same | ^GSPC |
| KXINXU | S&P 500 above/below, hourly (10:00-16:00 ET) | index at the hour | 12,230 traded strikes, 260 events, 38 days | 60, 30, 15, 5 (+10..1) | ^GSPC |
| KXINX | S&P 500 daily range (16:00) | index close | 580 traded strikes, 38 events | 125, 60, 15, 5 | ^GSPC |
| KXNASDAQ100U | Nasdaq-100 above/below, hourly | index at the hour | 12:00 and 16:00 ET events only: 8,631 traded strikes, 74 events, 38 days | 60, 30, 15, 5 (+10..1) | ^NDX |
| KXETHD | ETH above/below, hourly | CF ETH index, 60 s average | 17:00 ET events only: 918 traded strikes, 54 events | 60, 30, 15, 5 | Coinbase ETH-USD |
| KXBTC | BTC range, hourly | CF BTC index, 60 s average | 17:00 ET events only: 1,939 traded strikes, 54 events | 60, 30, 15, 5 | Coinbase BTC-USD |
| KXSOLD, KXXRPD | SOL / XRP above/below, hourly | CF indices, 60 s average | 17:00 ET events only: 1,088 and 886 traded strikes, 54 events each | 60, 30, 15, 5 | Coinbase SOL-USD, XRP-USD |
| KXWTI | WTI daily ranges | front-month WTI at the close (mostly 14:30 ET, some 18:30) | 1,039 traded strikes, 38 events, 37 days | 240, 120, 60, 15 | CL=F |

Not covered: KXBTCD (done in `research/crypto/out_KXBTCD.txt` and not redone), the crypto 15-minute windows, yearly,
monthly and one-touch series (KXINXY, KXBTCMAXY, KXBTCMAXMON ...: a few dozen events at most, and a separate helper
covers long-dated markets), Treasury-yield 15-minute series, Brent/platinum/palladium, and the gold/silver hourly and
daily series.

Free underlying prices come from the Yahoo Finance chart API (5-minute bars for 60 days, 1-minute bars for the last
~29 days) and from Coinbase Exchange public candles (5-minute bars for 58 days; 1-minute bars for the 4 hours before
each sampled crypto close). These are proxies. The 15-minute commodity markets settle on Pyth spot candles, and futures
stand in for them here. Yahoo's FX quotes stand in for Pyth FX, and Coinbase stands in for the CF Benchmarks indices.
Yahoo's 1-minute gold futures agree with the sign of Kalshi's settled 15-minute move in 98.3% of 1,624 windows
(correlation 0.989), with the settlement taken at the market's own close minute. Shifting by one minute either way drops
the correlation to 0.85-0.95 (`settlement.py`), so for gold the proxy is close.

**Direction of the sample.** Almost everything fell from November 1 to December 24: BTC -36%, ETH -30%, WTI -21%,
silver -14%, gold -6.6%, EUR/USD -4.1%, S&P 500 -2.5%, Nasdaq-100 -1.9%. In the 15-minute series "up" won 47.7-49.4%
of windows (gold 47.9% of 3,451), except USD/JPY (53.5%) and WTI (51.9%). So the one-sided cells (YES taker, NO taker)
mostly measure the trend. The YES+NO pooled rows (both sides, sorted by the price of the side bought) are closer to
neutral on direction.

## Method

- Quote: the YES bid and ask of the last 1-minute candle ending at or before close minus H, within the market's life.
  Kalshi only emits a candle in a minute when the quote or a trade changed, so the last candle is the standing quote.
  The spread is at most 6 cents. Quotes with an empty side (bid 0 or ask 1) are dropped along with the wide ones. Each
  table says how many quotes it kept and dropped.
- `common.legs` / `common.table`: YES and NO bought at the ask after the taker fee 0.07 p (1-p) (every series here
  has multiplier 1), plus the resting-bid upper bound (every bid fills, no fee). 90% ranges resample whole ET days,
  not single events, because all windows and strikes of a day move together. The first-half / second-half split is by
  close time.
- Bar for an interesting cell: 90% range above zero, both halves positive, 30+ events, 10+ days.
- Realistic resting bid: a YES bid at the quote's bid counts as filled only if a later trade before the close printed
  at least 1 cent below it. A NO bid (selling YES at the ask) counts only if a later trade printed at least 1 cent
  above the ask. There are two versions: one uses minute lows/highs, the other each minute's last trade only.
  KXGOLD15M's download kept only the last trade, so only the second version compares across all series.
- Model: lognormal with no drift. Volatility per minute comes from the last 2 hours of returns between consecutive
  bars (overnight gaps skipped); time = minutes to close. 15-minute series: P(up) = Phi(ln(S_t/S_open) / (sigma
  sqrt(tau))). Strike series: S_t is shifted by the median gap between Kalshi's settlement value and the free bar at
  the close over the previous 5 events; P(above K) = Phi(ln(S_t/K) / (sigma sqrt(tau))); ranges are taken as a
  difference. It was run twice: on 5-minute bars (whole sample, horizons on the 5-minute grid) and on 1-minute bars
  (last ~29 days; for crypto, the 4 hours before each close). Model trade: buy the side the model rates 3+ points
  above its ask plus fee.

## Results

### 1. Price bands (taker)

Of 1,958 taker cells (series x horizon x side x price band, for YES, NO and YES+NO pooled), 42 pass the bar. In 14 of
the 42 every bet won (n 31-75, 95-99 or 90-95 cents), so the day-resampled range collapses to a point. Even with fair
prices, 31 bets at 97 cents all win 39% of the time. A second run redrew every outcome at Kalshi's own mid, so that
every price is fair by construction (`null_scan.py`). Then 28 and 17 of the 1,958 cells passed in two runs. So
roughly 20-30 cells pass by chance. The excess in the real data is mostly NO cells (21 of the 42; 4 are YES cells,
17 pool both sides) in a falling market. The passing cells are scattered across series, horizons and bands, and no
pattern repeats. Full list in `out/SCAN.txt`.

What trading a coin flip costs, YES+NO pooled at 45-55 cents, 14 minutes before close (1 minute in):

| Series | return after fee | n |
|---|---|---|
| KXGOLD15M | -3.5% [-4.6, -2.3] | 1,935 |
| KXWTI15M | -5.0% [-6.7, -3.3] | 1,191 |
| KXNATGAS15M | -5.2% [-7.5, -3.3] | 1,408 |
| KXCOPPER15M | -5.2% [-7.8, -2.5] | 960 |
| KXSILVER15M | -7.9% [-9.5, -6.3] | 1,002 |
| KXGBPUSD15M | -7.5% [-10.3, -4.0] | 1,033 |
| KXINX15M | -7.8% [-12.8, -3.1] | 280 |
| KXUSDJPY15M | -9.6% [-12.4, -6.6] | 1,107 |
| KXEURUSD15M | -9.8% [-13.2, -6.3] | 1,027 |
| KXINXU (60 min before the hour) | -7.1% [-9.9, -4.1] | 508 |

The fee alone is 3.5% at 50 cents. Gold, with 1-cent spreads, costs only about the fee; the others cost the fee plus
part of the spread.

### 2. Model vs Kalshi (Brier on the same quotes; positive = Kalshi closer to the result)

| Series | min | 5-min bars: n, Kalshi, model, model - Kalshi [90%] | 1-min bars: n, Kalshi, model, model - Kalshi [90%] | model trades (1-min bars) |
|---|---|---|---|---|
| KXGOLD15M | 14 | - | 1642, 0.2331, 0.2351, +0.0020 [+0.0007, +0.0033] | -10.1% [-17.8%, -2.7%] n 319 |
| KXGOLD15M | 10 | 3299, 0.1843, 0.1881, +0.0038 [+0.0024, +0.0051] | 1639, 0.1881, 0.1909, +0.0028 [+0.0014, +0.0042] | -7.6% [-13.4%, -1.7%] n 584 |
| KXGOLD15M | 5 | 3293, 0.1250, 0.1285, +0.0035 [+0.0025, +0.0044] | 1636, 0.1261, 0.1291, +0.0030 [+0.0016, +0.0044] | -4.7% [-13.4%, +3.1%] n 678 |
| KXGOLD15M | 2 | - | 1602, 0.0804, 0.0812, +0.0007 [-0.0014, +0.0027] | +11.2% [-0.4%, +24.4%] n 570 |
| KXWTI15M | 14 | - | 1626, 0.2300, 0.2311, +0.0011 [-0.0009, +0.0032] | +1.1% [-6.4%, +8.8%] n 352 |
| KXWTI15M | 10 | 1665, 0.1883, 0.1898, +0.0015 [-0.0008, +0.0037] | 1609, 0.1897, 0.1904, +0.0007 [-0.0016, +0.0027] | +5.4% [-1.5%, +11.8%] n 543 |
| KXWTI15M | 5 | 1663, 0.1277, 0.1314, +0.0037 [+0.0014, +0.0059] | 1611, 0.1288, 0.1315, +0.0026 [+0.0008, +0.0045] | -0.8% [-6.8%, +6.3%] n 641 |
| KXWTI15M | 2 | - | 1599, 0.0769, 0.0823, +0.0054 [+0.0025, +0.0082] | -4.9% [-13.2%, +5.0%] n 599 |
| KXSILVER15M | 14 | - | 1600, 0.2305, 0.2332, +0.0027 [+0.0010, +0.0042] | -2.5% [-9.1%, +4.4%] n 506 |
| KXSILVER15M | 10 | 1665, 0.1827, 0.1876, +0.0049 [+0.0023, +0.0073] | 1575, 0.1804, 0.1851, +0.0048 [+0.0024, +0.0070] | -6.1% [-12.5%, +0.3%] n 715 |
| KXSILVER15M | 5 | 1662, 0.1206, 0.1260, +0.0054 [+0.0036, +0.0071] | 1570, 0.1178, 0.1234, +0.0055 [+0.0037, +0.0070] | -3.4% [-10.1%, +2.9%] n 742 |
| KXSILVER15M | 2 | - | 1553, 0.0728, 0.0783, +0.0056 [+0.0035, +0.0078] | -7.3% [-15.4%, +0.0%] n 647 |
| KXNATGAS15M | 14 | - | 1492, 0.2331, 0.2365, +0.0034 [+0.0012, +0.0056] | -7.3% [-14.5%, -0.2%] n 405 |
| KXNATGAS15M | 10 | 1658, 0.1890, 0.1966, +0.0077 [+0.0040, +0.0112] | 1488, 0.1890, 0.1951, +0.0061 [+0.0021, +0.0098] | -0.0% [-6.9%, +7.8%] n 676 |
| KXNATGAS15M | 5 | 1597, 0.1213, 0.1384, +0.0170 [+0.0121, +0.0219] | 1414, 0.1190, 0.1358, +0.0169 [+0.0121, +0.0219] | -5.0% [-11.0%, +1.0%] n 767 |
| KXNATGAS15M | 2 | - | 1078, 0.0892, 0.1223, +0.0331 [+0.0241, +0.0425] | -10.1% [-17.5%, -3.0%] n 605 |
| KXCOPPER15M | 14 | - | 1551, 0.2321, 0.2341, +0.0020 [-0.0005, +0.0042] | -4.3% [-13.6%, +4.4%] n 467 |
| KXCOPPER15M | 10 | 1661, 0.1852, 0.1889, +0.0038 [+0.0010, +0.0065] | 1508, 0.1821, 0.1865, +0.0043 [+0.0018, +0.0069] | -9.1% [-17.0%, -1.7%] n 620 |
| KXCOPPER15M | 5 | 1582, 0.1305, 0.1348, +0.0043 [+0.0017, +0.0068] | 1434, 0.1263, 0.1301, +0.0037 [+0.0017, +0.0059] | -0.2% [-6.8%, +6.3%] n 667 |
| KXCOPPER15M | 2 | - | 1087, 0.1055, 0.1124, +0.0068 [+0.0037, +0.0100] | -3.3% [-12.8%, +5.3%] n 551 |
| KXEURUSD15M | 14 | - | 1749, 0.2347, 0.2531, +0.0184 [+0.0128, +0.0240] | -5.4% [-11.8%, +1.1%] n 1062 |
| KXEURUSD15M | 10 | 1814, 0.1952, 0.2209, +0.0256 [+0.0193, +0.0331] | 1793, 0.1965, 0.2187, +0.0221 [+0.0157, +0.0291] | -11.3% [-18.6%, -4.6%] n 1131 |
| KXEURUSD15M | 5 | 1694, 0.1370, 0.1702, +0.0333 [+0.0269, +0.0398] | 1674, 0.1384, 0.1690, +0.0307 [+0.0247, +0.0367] | -8.4% [-13.3%, -3.1%] n 1101 |
| KXEURUSD15M | 2 | - | 1221, 0.1161, 0.1672, +0.0511 [+0.0381, +0.0631] | -10.0% [-18.4%, -1.4%] n 860 |
| KXUSDJPY15M | 14 | - | 1754, 0.2294, 0.2335, +0.0040 [+0.0013, +0.0066] | -13.2% [-21.2%, -5.6%] n 455 |
| KXUSDJPY15M | 10 | 1813, 0.1882, 0.1937, +0.0055 [+0.0026, +0.0084] | 1792, 0.1891, 0.1948, +0.0056 [+0.0033, +0.0079] | -4.3% [-8.2%, +0.4%] n 745 |
| KXUSDJPY15M | 5 | 1719, 0.1308, 0.1367, +0.0059 [+0.0025, +0.0093] | 1696, 0.1312, 0.1373, +0.0060 [+0.0031, +0.0089] | -3.4% [-10.6%, +4.5%] n 796 |
| KXUSDJPY15M | 2 | - | 1231, 0.1086, 0.1240, +0.0154 [+0.0112, +0.0197] | -10.5% [-17.9%, -2.5%] n 627 |
| KXGBPUSD15M | 14 | - | 1707, 0.2310, 0.2494, +0.0185 [+0.0132, +0.0237] | -9.2% [-14.9%, -4.1%] n 976 |
| KXGBPUSD15M | 10 | 1768, 0.1798, 0.2029, +0.0231 [+0.0182, +0.0284] | 1745, 0.1809, 0.2023, +0.0214 [+0.0167, +0.0263] | -12.8% [-17.3%, -7.9%] n 1026 |
| KXGBPUSD15M | 5 | 1645, 0.1296, 0.1544, +0.0248 [+0.0195, +0.0300] | 1624, 0.1309, 0.1532, +0.0223 [+0.0171, +0.0274] | -5.8% [-12.0%, -0.6%] n 964 |
| KXGBPUSD15M | 2 | - | 1155, 0.1096, 0.1438, +0.0342 [+0.0257, +0.0432] | -2.9% [-10.4%, +4.8%] n 734 |
| KXINX15M | 14 | - | 469, 0.2287, 0.2317, +0.0030 [-0.0002, +0.0064] | -17.4% [-46.3%, +7.4%] n 68 |
| KXINX15M | 10 | 476, 0.1905, 0.1926, +0.0021 [-0.0017, +0.0057] | 473, 0.1910, 0.1921, +0.0010 [-0.0026, +0.0045] | +0.8% [-12.7%, +14.2%] n 149 |
| KXINX15M | 5 | 458, 0.1231, 0.1307, +0.0076 [+0.0044, +0.0110] | 455, 0.1238, 0.1294, +0.0056 [+0.0022, +0.0093] | -9.7% [-24.2%, +4.6%] n 175 |
| KXINX15M | 2 | - | 317, 0.1010, 0.1042, +0.0032 [-0.0009, +0.0076] | +2.8% [-13.6%, +21.1%] n 151 |
| KXINXU | 60 | 3989, 0.1298, 0.1326, +0.0028 [+0.0006, +0.0052] | 1619, 0.1416, 0.1407, -0.0010 [-0.0041, +0.0023] | +18.3% [-2.7%, +41.1%] n 482 |
| KXINXU | 30 | 3243, 0.1228, 0.1248, +0.0020 [+0.0002, +0.0040] | 1384, 0.1301, 0.1308, +0.0007 [-0.0020, +0.0034] | +9.2% [-5.7%, +24.4%] n 463 |
| KXINXU | 15 | 2958, 0.1174, 0.1222, +0.0048 [+0.0028, +0.0067] | 1257, 0.1255, 0.1288, +0.0034 [+0.0008, +0.0064] | -4.1% [-10.7%, +1.9%] n 492 |
| KXINXU | 5 | 1565, 0.1231, 0.1254, +0.0023 [+0.0004, +0.0043] | 678, 0.1287, 0.1304, +0.0017 [-0.0020, +0.0052] | +1.3% [-9.9%, +11.3%] n 253 |
| KXNASDAQ100U | 60 | 3211, 0.1246, 0.1307, +0.0062 [+0.0029, +0.0093] | 1283, 0.1611, 0.1637, +0.0026 [-0.0035, +0.0082] | -1.5% [-39.9%, +34.0%] n 401 |
| KXNASDAQ100U | 30 | 2448, 0.1437, 0.1484, +0.0047 [-0.0002, +0.0101] | 982, 0.1707, 0.1771, +0.0064 [-0.0009, +0.0140] | -5.1% [-19.8%, +15.1%] n 473 |
| KXNASDAQ100U | 15 | 1874, 0.1423, 0.1502, +0.0079 [+0.0024, +0.0135] | 826, 0.1554, 0.1678, +0.0124 [+0.0048, +0.0200] | -19.1% [-33.1%, -5.3%] n 421 |
| KXNASDAQ100U | 5 | 311, 0.1336, 0.1231, -0.0104 [-0.0211, +0.0016] | 157, 0.1259, 0.1255, -0.0005 [-0.0119, +0.0101] | -1.2% [-28.0%, +40.2%] n 92 |
| KXINX | 125 | 203, 0.1138, 0.1194, +0.0056 [+0.0012, +0.0106] | 91, 0.1190, 0.1227, +0.0037 [-0.0046, +0.0125] | -1.8% [-60.3%, +32.1%] n 28 |
| KXINX | 60 | 172, 0.1236, 0.1249, +0.0013 [-0.0043, +0.0071] | 74, 0.1469, 0.1468, -0.0002 [-0.0078, +0.0068] | +2.3% [-46.3%, +35.9%] n 10 |
| KXINX | 15 | 125, 0.1616, 0.1742, +0.0126 [-0.0007, +0.0280] | 57, 0.1946, 0.2164, +0.0218 [-0.0012, +0.0442] | -17.9% [-37.6%, +0.9%] n 35 |
| KXINX | 5 | 78, 0.1963, 0.2113, +0.0150 [-0.0047, +0.0370] | 34, 0.2050, 0.2023, -0.0027 [-0.0369, +0.0407] | -3.2% [-30.4%, +28.0%] n 24 |
| KXETHD | 60 | 102, 0.0892, 0.0928, +0.0036 [-0.0016, +0.0090] | 102, 0.0892, 0.0918, +0.0026 [-0.0019, +0.0074] | -14.0% [-53.2%, +11.8%] n 22 |
| KXETHD | 30 | 58, 0.0889, 0.0946, +0.0056 [-0.0039, +0.0151] | 58, 0.0889, 0.0930, +0.0040 [-0.0030, +0.0102] | -47.0% [-100.0%, +81.3%] n 10 |
| KXETHD | 15 | 40, 0.0870, 0.0885, +0.0015 [-0.0135, +0.0162] | 40, 0.0870, 0.0894, +0.0024 [-0.0095, +0.0128] | -10.7% [-65.3%, +41.7%] n 14 |
| KXETHD | 5 | 20, 0.0954, 0.0945, -0.0008 [-0.0091, +0.0077] | 20, 0.0954, 0.0963, +0.0009 [-0.0072, +0.0099] | +14.5% [-100.0%, +56.1%] n 8 |
| KXBTC | 60 | 344, 0.0981, 0.1005, +0.0024 [-0.0011, +0.0062] | 344, 0.0981, 0.0984, +0.0003 [-0.0020, +0.0026] | +2.0% [-11.1%, +15.2%] n 41 |
| KXBTC | 30 | 268, 0.0897, 0.0948, +0.0051 [+0.0003, +0.0102] | 268, 0.0897, 0.0956, +0.0059 [+0.0023, +0.0098] | -28.6% [-50.5%, -9.6%] n 62 |
| KXBTC | 15 | 211, 0.0942, 0.0971, +0.0030 [-0.0025, +0.0092] | 211, 0.0942, 0.0993, +0.0051 [-0.0003, +0.0109] | -8.9% [-28.5%, +10.0%] n 53 |
| KXBTC | 5 | 129, 0.0940, 0.1115, +0.0176 [+0.0106, +0.0250] | 129, 0.0940, 0.1156, +0.0216 [+0.0131, +0.0302] | -59.0% [-84.5%, -30.1%] n 56 |
| KXSOLD | 60 | 77, 0.1108, 0.1093, -0.0015 [-0.0086, +0.0058] | 77, 0.1108, 0.1108, +0.0000 [-0.0066, +0.0063] | -37.2% [-100.0%, +41.4%] n 14 |
| KXSOLD | 30 | 76, 0.0836, 0.0813, -0.0024 [-0.0090, +0.0031] | 76, 0.0836, 0.0840, +0.0004 [-0.0066, +0.0060] | +26.5% [-34.7%, +92.6%] n 21 |
| KXSOLD | 15 | 55, 0.0724, 0.0721, -0.0003 [-0.0091, +0.0079] | 55, 0.0724, 0.0720, -0.0005 [-0.0098, +0.0083] | +9.4% [-49.9%, +86.2%] n 19 |
| KXSOLD | 5 | 19, 0.0979, 0.1179, +0.0200 [+0.0079, +0.0332] | 19, 0.0979, 0.1091, +0.0112 [-0.0107, +0.0289] | -20.5% [-100.0%, +150.8%] n 9 |
| KXXRPD | 60 | 57, 0.0953, 0.0952, -0.0001 [-0.0077, +0.0081] | 57, 0.0953, 0.0932, -0.0021 [-0.0086, +0.0047] | -0.2% [-69.6%, +88.0%] n 9 |
| KXXRPD | 30 | 44, 0.0923, 0.0939, +0.0016 [-0.0053, +0.0077] | 44, 0.0923, 0.0951, +0.0028 [-0.0043, +0.0091] | -60.1% [-100.0%, -27.6%] n 10 |
| KXXRPD | 15 | 29, 0.0776, 0.0773, -0.0003 [-0.0089, +0.0075] | 29, 0.0776, 0.0809, +0.0033 [-0.0056, +0.0124] | -29.4% [-100.0%, +72.4%] n 10 |
| KXXRPD | 5 | 11, 0.0096, 0.0384, +0.0288 [+0.0041, +0.0710] | 11, 0.0096, 0.0419, +0.0324 [+0.0064, +0.0707] | -100.0% [-100.0%, -100.0%] n 5 |
| KXWTI | 240 | 353, 0.1056, 0.1111, +0.0055 [-0.0027, +0.0166] | 103, 0.0886, 0.0912, +0.0026 [-0.0040, +0.0104] | +15.2% [-39.6%, +69.9%] n 40 |
| KXWTI | 120 | 243, 0.0801, 0.0923, +0.0122 [+0.0027, +0.0263] | 74, 0.0698, 0.0789, +0.0091 [+0.0011, +0.0191] | -5.2% [-66.6%, +61.1%] n 26 |
| KXWTI | 60 | 154, 0.0954, 0.1174, +0.0220 [+0.0038, +0.0496] | 39, 0.0848, 0.1041, +0.0193 [+0.0034, +0.0429] | -61.7% [-100.0%, -36.9%] n 8 |
| KXWTI | 15 | 101, 0.0876, 0.1131, +0.0255 [+0.0071, +0.0498] | 28, 0.0634, 0.0816, +0.0182 [-0.0106, +0.0666] | +1.8% [-31.3%, +19.1%] n 10 |

Kalshi's price was closer to the result than the free-data model almost everywhere. With 1-minute bars the model's
Brier was lower in 6 of 68 rows, and with 5-minute bars in 7 of 50. None of those had a 90% range below zero, and all
were small or near zero: the Nasdaq-100 5 minutes before close on 5-minute bars, -0.0104 [-0.0211, +0.0016], n 311,
gone on 1-minute bars; the S&P hourly 60 minutes before, -0.0010 [-0.0041, +0.0023]; and a few crypto and S&P daily rows
with n 20-77. Kalshi was closer with a range above zero in 36 of the 68 and 30 of the 50. The FX models were far worse,
because Yahoo's FX quotes are not Pyth's. Trading the model's disagreements lost in most rows, and no row has a range
above zero. The best ones are the S&P hourly at 60 minutes, +18.3% [-2.7, +41.1], n 482, and gold 1 minute before
close, +14.8% [+3.8, +26.6] (section 5, where it fails out of sample).

### 3. Near-certain side (taker, ask 95-99.5 cents)

| Series | min | n | days | won | avg ask | return after fee [90%] |
|---|---|---|---|---|---|---|
| KXGOLD15M | 10 | 83 | 37 | 97.6% | 96.4 | +1.0% [-2.2%, +3.5%] |
| KXGOLD15M | 5 | 877 | 47 | 97.9% | 97.6 | +0.2% [-0.6%, +1.0%] |
| KXGOLD15M | 2 | 993 | 47 | 98.1% | 97.8 | +0.1% [-0.6%, +0.8%] |
| KXWTI15M | 10 | 31 | 16 | 100.0% | 96.6 | +3.3% [+3.1%, +3.5%] |
| KXWTI15M | 5 | 427 | 26 | 99.1% | 97.6 | +1.3% [+0.6%, +2.0%] |
| KXWTI15M | 2 | 533 | 26 | 98.5% | 97.8 | +0.6% [-0.6%, +1.5%] |
| KXSILVER15M | 10 | 37 | 18 | 100.0% | 96.4 | +3.4% [+3.1%, +3.7%] |
| KXSILVER15M | 5 | 428 | 25 | 98.1% | 97.6 | +0.4% [-0.9%, +1.4%] |
| KXSILVER15M | 2 | 473 | 24 | 98.5% | 97.8 | +0.5% [-0.3%, +1.4%] |
| KXNATGAS15M | 10 | 52 | 23 | 100.0% | 96.0 | +3.9% [+3.6%, +4.1%] |
| KXNATGAS15M | 5 | 436 | 26 | 98.4% | 97.4 | +0.8% [-0.7%, +2.0%] |
| KXNATGAS15M | 2 | 649 | 27 | 97.4% | 97.6 | -0.4% [-1.3%, +0.6%] |
| KXCOPPER15M | 10 | 57 | 19 | 94.7% | 96.2 | -1.8% [-7.5%, +2.1%] |
| KXCOPPER15M | 5 | 484 | 25 | 97.5% | 97.1 | +0.2% [-1.1%, +1.3%] |
| KXCOPPER15M | 2 | 529 | 25 | 97.7% | 97.6 | +0.0% [-0.9%, +0.9%] |
| KXEURUSD15M | 10 | 79 | 23 | 93.7% | 96.5 | -3.1% [-7.3%, +1.5%] |
| KXEURUSD15M | 5 | 461 | 25 | 96.7% | 97.4 | -0.9% [-2.2%, +0.4%] |
| KXEURUSD15M | 2 | 508 | 25 | 97.0% | 97.7 | -0.9% [-2.3%, +0.6%] |
| KXUSDJPY15M | 10 | 45 | 18 | 97.8% | 96.3 | +1.3% [-2.4%, +3.8%] |
| KXUSDJPY15M | 5 | 422 | 25 | 97.2% | 97.1 | -0.2% [-1.2%, +0.9%] |
| KXUSDJPY15M | 2 | 539 | 25 | 96.8% | 97.6 | -0.9% [-2.3%, +0.5%] |
| KXGBPUSD15M | 10 | 65 | 21 | 95.4% | 96.4 | -1.3% [-6.1%, +2.2%] |
| KXGBPUSD15M | 5 | 463 | 25 | 96.1% | 97.4 | -1.5% [-2.8%, -0.3%] |
| KXGBPUSD15M | 2 | 505 | 25 | 96.2% | 97.5 | -1.5% [-3.0%, +0.1%] |
| KXINX15M | 5 | 100 | 20 | 98.0% | 97.3 | +0.5% [-2.2%, +2.6%] |
| KXINX15M | 2 | 115 | 20 | 99.1% | 97.3 | +1.7% [+0.1%, +2.7%] |
| KXINXU | 60 | 1823 | 38 | 95.3% | 97.6 | -2.5% [-3.8%, -1.1%] |
| KXINXU | 30 | 1580 | 38 | 95.4% | 97.6 | -2.5% [-4.1%, -0.9%] |
| KXINXU | 15 | 1148 | 38 | 96.3% | 97.6 | -1.5% [-2.9%, -0.1%] |
| KXINXU | 5 | 677 | 38 | 94.8% | 97.6 | -3.0% [-5.2%, -1.1%] |
| KXNASDAQ100U | 60 | 1171 | 38 | 95.8% | 97.6 | -2.0% [-4.9%, +0.4%] |
| KXNASDAQ100U | 30 | 926 | 38 | 93.2% | 97.6 | -4.7% [-8.3%, -1.5%] |
| KXNASDAQ100U | 15 | 755 | 38 | 93.4% | 97.6 | -4.5% [-7.9%, -1.5%] |
| KXNASDAQ100U | 5 | 190 | 37 | 94.2% | 98.1 | -4.1% [-7.7%, -0.3%] |
| KXINX | 125 | 77 | 33 | 96.1% | 97.6 | -1.7% [-5.8%, +1.3%] |
| KXINX | 60 | 71 | 37 | 95.8% | 97.6 | -2.0% [-6.5%, +2.0%] |
| KXINX | 15 | 44 | 28 | 90.9% | 97.8 | -7.2% [-17.7%, -0.0%] |
| KXINX | 5 | 30 | 19 | 96.7% | 97.2 | -0.7% [-7.1%, +2.9%] |
| KXETHD | 60 | 69 | 38 | 95.7% | 98.1 | -2.6% [-7.0%, +0.6%] |
| KXETHD | 30 | 33 | 27 | 100.0% | 98.1 | +1.8% [+1.4%, +2.2%] |
| KXETHD | 15 | 22 | 20 | 100.0% | 97.9 | +2.0% [+1.5%, +2.4%] |
| KXBTC | 60 | 166 | 54 | 97.0% | 98.0 | -1.1% [-3.2%, +0.8%] |
| KXBTC | 30 | 118 | 51 | 100.0% | 97.9 | +2.0% [+1.8%, +2.1%] |
| KXBTC | 15 | 93 | 48 | 100.0% | 97.8 | +2.1% [+1.9%, +2.3%] |
| KXBTC | 5 | 56 | 32 | 100.0% | 98.1 | +1.8% [+1.6%, +2.1%] |
| KXSOLD | 60 | 56 | 35 | 94.6% | 98.1 | -3.7% [-9.7%, +0.2%] |
| KXSOLD | 30 | 35 | 24 | 100.0% | 97.8 | +2.1% [+1.8%, +2.5%] |
| KXSOLD | 15 | 32 | 28 | 100.0% | 97.7 | +2.2% [+1.9%, +2.5%] |
| KXXRPD | 60 | 43 | 26 | 100.0% | 98.6 | +1.4% [+1.2%, +1.6%] |
| KXWTI | 240 | 176 | 34 | 97.7% | 97.8 | -0.2% [-3.7%, +2.2%] |
| KXWTI | 120 | 135 | 35 | 99.3% | 97.9 | +1.2% [-0.5%, +2.1%] |
| KXWTI | 60 | 90 | 32 | 97.8% | 98.0 | -0.4% [-3.4%, +2.0%] |
| KXWTI | 15 | 65 | 31 | 98.5% | 98.0 | +0.3% [-2.5%, +2.0%] |

**Commodity and FX 15-minute markets:** the 95-99 cent side won about as often as priced. Returns were -1.5% to +1.3%
in the rows with 400+ bets, and the +3-4% rows are small samples in which every bet won.

**The two hourly index series are the exception.** The near-certain side failed more often than its price said.

- **S&P 500 hourly (KXINXU):** -1.5% to -3.0% after the fee at every horizon, every 90% range below zero (n
  677-1,823, 38 days). It won 94.8-96.3% at an average ask of 97.6.
- **Nasdaq-100 hourly (KXNASDAQ100U):** -2.0% [-4.9, +0.4] at 60 minutes, then -4.1% to -4.7% at 30, 15 and 5 minutes
  (n 190-926), with those ranges below zero.
- **At the mid:** the S&P strikes are close to fair (`calib.py`: favourite's mid 95-99 cents, -0.4 [-1.5, +0.8]
  points at 60 minutes, -1.3 [-3.3, +0.5] at 5). So most of the S&P loss is the half-spread and the fee. The
  Nasdaq-100's mid was -2.9 [-6.5, +0.3] points at 30 minutes and -2.5 [-5.7, +0.2] at 15.
- **S&P daily range (KXINX):** leans the same way, on small samples.

**Crypto is in section 7.** WTI daily was about fair.

### 4. Resting bids

Upper bound (every bid fills): 207 of 1,966 cells pass the bar, as in every earlier category. When a bid counts only
if a later trade printed through it, every series lost at every horizon (YES and NO pooled):

| Series | printed-through rule (minute lows/highs), by horizon | last-trade rule, by horizon |
|---|---|---|
| KXGOLD15M | 14: -19.8%; 10: -19.9%; 5: -27.9%; 2: -50.7% | 14: -19.8%; 10: -19.9%; 5: -27.9%; 2: -50.7% |
| KXWTI15M | 14: -3.7%; 10: -4.1%; 5: -3.8%; 2: -3.8% | 14: -18.8%; 10: -20.7%; 5: -25.6%; 2: -51.5% |
| KXSILVER15M | 14: -3.6%; 10: -4.0%; 5: -3.4%; 2: -3.3% | 14: -18.7%; 10: -20.0%; 5: -25.3%; 2: -49.2% |
| KXNATGAS15M | 14: -3.5%; 10: -3.6%; 5: -3.5%; 2: -2.5% | 14: -18.2%; 10: -21.6%; 5: -25.4%; 2: -50.2% |
| KXCOPPER15M | 14: -5.7%; 10: -5.8%; 5: -5.4%; 2: -5.5% | 14: -19.4%; 10: -19.1%; 5: -24.6%; 2: -48.9% |
| KXEURUSD15M | 14: -5.0%; 10: -6.2%; 5: -5.2%; 2: -4.6% | 14: -18.4%; 10: -19.8%; 5: -24.9%; 2: -48.5% |
| KXUSDJPY15M | 14: -5.1%; 10: -5.2%; 5: -5.4%; 2: -5.3% | 14: -18.3%; 10: -19.2%; 5: -25.6%; 2: -49.5% |
| KXGBPUSD15M | 14: -5.7%; 10: -6.9%; 5: -5.5%; 2: -5.0% | 14: -18.8%; 10: -21.0%; 5: -24.5%; 2: -47.4% |
| KXINX15M | 14: -5.5%; 10: -4.5%; 5: -6.7%; 2: -4.9% | 14: -17.8%; 10: -20.5%; 5: -27.9%; 2: -48.2% |
| KXINXU | 60: -8.7%; 30: -11.8%; 15: -7.9%; 5: -13.6% | 60: -10.4%; 30: -14.3%; 15: -13.0%; 5: -26.0% |
| KXNASDAQ100U | 60: -14.3%; 30: -20.4%; 15: -20.4%; 5: -31.6% | 60: -15.0%; 30: -21.3%; 15: -21.8%; 5: -42.8% |
| KXINX | 125: -6.3%; 60: -6.6%; 15: -9.6%; 5: -17.2% | 125: -6.4%; 60: -7.0%; 15: -12.6%; 5: -21.3% |
| KXETHD | 60: -5.6%; 30: -2.6%; 15: -13.8%; 5: -3.8% | 60: -12.4%; 30: -9.5%; 15: -18.7%; 5: -26.0% |
| KXBTC | 60: -4.1%; 30: -3.1%; 15: -6.5%; 5: -3.7% | 60: -6.2%; 30: -5.1%; 15: -10.7%; 5: -20.6% |
| KXSOLD | 60: -11.7%; 30: -4.7%; 15: -7.0%; 5: -18.0% | 60: -12.5%; 30: -8.2%; 15: -7.7%; 5: -35.9% |
| KXXRPD | 60: -4.2%; 30: -1.4%; 15: -1.8%; 5: -9.6% | 60: -6.9%; 30: -1.7%; 15: -2.0%; 5: -9.1% |
| KXWTI | 240: -6.3%; 120: -3.6%; 60: -4.6%; 15: -4.1% | 240: -6.5%; 120: -5.2%; 60: -6.7%; 15: -7.3% |

On minute lows/highs the losses were:

- commodity and FX 15-minute: -2.5% to -6.9%
- S&P 15-minute: -4.5% to -6.7%
- S&P hourly: -7.9% to -13.6%
- Nasdaq-100 hourly: -14.3% to -31.6%
- S&P daily: -6.3% to -17.2%
- crypto hourly: -1.4% to -18.0%
- WTI daily: -3.6% to -6.3%

The 90% ranges are below zero in nearly every row. Gold's download kept only each minute's last trade, so its two
columns are the same rule. Judged on each minute's last trade only, the 15-minute series lose -17.8% to -51.5%. The
bids that fill are the ones the price runs through. This is the same adverse selection as in tennis and weather.

### 5. Lead found in gold, then tested on eight other series: not replicated

In KXGOLD15M, 1-3 minutes before close, the cheap side won more often than priced:

- YES+NO pooled at 10-20 cents, 2 minutes before close: +20.2% [-0.6, +42.4].
- NO at 10-20 cents: +42.7% [+15.0, +71.3] (n 184, both halves +36 / +49%).
- Favourites at 70-90 cents: -7% to -10%.
- Buying the side the 1-minute model rated 3+ points above ask + fee: +11.2% [-0.4, +24.4] at 2 minutes and +14.8%
  [+3.8, +26.6] at 1 minute (n 465-570, 24 days).

This was found after looking at 160 gold cells. So two rules were fixed and applied unchanged to the other eight
15-minute series (`late.py`): LONGSHOT = buy the side priced 10-30 cents; MODEL = the model rule above.

| Series | LONGSHOT 2 min | LONGSHOT 1 min | MODEL 2 min | MODEL 1 min |
|---|---|---|---|---|
| KXGOLD15M (found here) | +14.4% [-1.0, +30.5] n 646 | +12.3% [-7.4, +31.6] | +11.2% [-0.4, +24.4] n 570 | +14.8% [+3.8, +26.6] |
| KXWTI15M | -19.6% [-34.0, -7.2] n 478 | +0.9% [-17.5, +20.4] | -4.9% [-13.2, +5.0] | +6.5% [-2.1, +16.5] |
| KXSILVER15M | -7.1% [-21.9, +8.6] | -13.3% [-32.2, +7.6] | -7.3% [-15.4, 0.0] | +2.0% [-5.7, +9.9] |
| KXNATGAS15M | -2.6% [-18.5, +13.7] | -5.5% [-22.4, +12.3] | -10.1% [-17.5, -3.0] | -7.4% [-16.5, +0.6] |
| KXCOPPER15M | -5.7% [-19.1, +7.7] | +3.6% [-15.4, +24.8] | -3.3% [-12.8, +5.3] | +4.6% [-5.0, +15.9] |
| KXEURUSD15M | -9.8% [-25.9, +7.3] | -26.7% [-43.5, -4.0] | -10.0% [-18.4, -1.4] | -4.9% [-12.9, +4.4] |
| KXUSDJPY15M | -4.2% [-15.6, +8.7] | -8.1% [-31.0, +16.2] | -10.5% [-17.9, -2.5] | -3.2% [-14.5, +8.9] |
| KXGBPUSD15M | -11.6% [-27.0, +4.4] | -10.1% [-34.4, +16.5] | -2.9% [-10.4, +4.8] | +4.2% [-3.2, +10.7] |
| KXINX15M | -14.5% [-35.3, +9.9] | -24.3% [-57.7, +9.9] | +2.8% [-13.6, +21.1] | +12.2% [-7.0, +31.8] |

The longshot rule lost in all eight series at 2 minutes. The model rule was negative in six of eight at 2 minutes
and mixed at 1 minute, with no range above zero. In gold itself the same rules lost 3-5 minutes before close
(LONGSHOT -12.8% at 5 minutes, -14.4% at 4). One more explanation was ruled out: that the outcome depends on a minute
after the market closes (it does not; see Data). Treat the gold result as chance.

### 6. S&P 500 and Nasdaq-100 hourly: favourites too dear

**The S&P favourite is 2-4 points too dear at the mid.** In KXINXU the favourite's mid was 2-4 points above how often
it won, in the 70-90 cent range, at every horizon (`calib.py`; n 276-976):

- 80-90 cents: -3.4 [-6.0, -1.0] points at 60 minutes, -2.3 [-4.4, -0.2] at 15, and -4.4 [-8.0, -1.3] at 5.
- It held on YES and NO alike, so it is not the sample's direction, and it held in both halves.

**At the ask, that is a steady loss.** Bought at the ask, S&P favourites at 70-90 cents lost 8-10% after a ~1% fee at
every minute from 10 to 3 before the hour (`late_index.py`, `out/LATE_INDEX.txt`). Every range was below zero and both
halves were negative (for example 5 minutes before: won 74.1% at 80.9 cents, -9.6% [-13.1, -6.0], n 444). At 1-2
minutes before the hour they were about fair.

**The Nasdaq-100 partly agrees** (`calib.py`; n 194-700):

- At 60 minutes its mid was calibrated within a point in every band.
- At 30 minutes: 70-80 cents -7.3 [-12.5, -2.6] points, 90-95 -3.2 [-7.2, +0.9], 95-99 -2.9 [-6.5, +0.3].
- At 15 minutes: -3.0, -4.3, -3.9 and -2.5 points in the 70-80 / 80-90 / 90-95 / 95-99 bands, each range touching zero.
- From 10 to 4 minutes before the hour its 70-90 cent favourites lost 12-25% at the ask (n 26-383).

**The mirror trade is buying the cheap side.**

- At the ask, 4-10 minutes before the hour: S&P 10-30 cents pooled +7.6% to +14.4% (n 447-784; only the 6-minute
  range excludes zero, +14.4% [+2.0, +26.0]). Nasdaq-100 +12.7% to +97.8% (n 42-475, ranges above zero at 4-7
  minutes; its halves disagree at 6-10 minutes).
- The cell that first flagged it was KXINXU 5 minutes before the hour, 10-20 cents, +28.1% [+5.5, +52.4], n 312.
  Halves were +8.6% / +47.9%.
- It is not steady. At 60 / 30 / 15 minutes the S&P 10-20 cent side returned +5.4%, +7.2% and -3.1% (ranges spanning
  zero). At 1 minute it lost -48.7% [-70.9, -23.1] (won 7.6% at 13.9 cents).

**As a resting bid, the cheap side loses** (`underdog_maker.py`, `out/UNDERDOG_MAKER.txt`). The bid does not pay the
spread and fee. But counted only when a later trade printed through it, the S&P 10-20 cent bids lost -11.1%, -3.3%,
-15.2% and -37.7% at 60 / 30 / 15 / 5 minutes. The filled bids won 13.1%, 14.1%, 12.3% and 9.1% at ~14.6 cents, against
15-20% for the same band bought at the ask. The bids that fill are the ones the price moved away from. The Nasdaq-100's
lost more (-17.9% to -33.2% at 60-15 minutes).

### 7. Crypto above/below and ranges (17:00 ET events)

**Most quotes are too wide for the 6-cent filter.** Near the close, few strikes have a spread of 6 cents or less:

| Series | Quotes kept, 60 min before | Quotes kept, 5 min before | Traded strikes |
|---|---|---|---|
| BTC range | 365 | 136 | 1,939 |
| ETH | 111 | 23 | 918 |
| SOL | 80 | 19 | 1,088 |
| XRP | 59 | 13 | 886 |

So the tables are small.

**Price bands.** No cell passed the bar except near-certain cells in which every bet won. Longshots lost:

- BTC range at 2-10 cents: -26.5% at 60 minutes (n 186).
- At 30 and 15 minutes, 0 of 129 and 0 of 105 won.

**Near-certain side.** At 60 minutes it failed a little more often than priced:

- BTC 97.0% won at 98.0 cents, -1.1% [-3.2, +0.8], n 166.
- ETH -2.6% [-7.0, +0.6], n 69.
- SOL -3.7% [-9.7, +0.2], n 56.
- XRP: all 43 won.

At 5-30 minutes 455 of 456 near-certain bets won across the four coins, at ~97.9 cents (+1.7% to +2.3% in the rows where all won). The
one loss was an XRP bet at 30 minutes. These bets are far from independent:

- The same strike recurs at each horizon.
- Every strike of a coin on a day sits on the same side of one price.
- BTC's 267 are all NO bets on ranges.

The 51 or so BTC days are the real sample. That makes "no failure" unremarkable at a ~2% failure rate, and the
60-minute rows show failures. The earlier KXBTCD study (`research/crypto/out_KXBTCD.txt`, 7 days) found 97-99.5
cents -1.3% to +0.8% across horizons and 90-97 cents +3.9% [+1.8, +5.9] at 10 minutes, so the hint repeats but is weak.

**Model.** On 1-minute Coinbase bars the model tied Kalshi on BTC at 60 minutes, +0.0003 [-0.0020, +0.0026], n 344.
Kalshi was closer at 30 minutes, +0.0059 [+0.0023, +0.0098], and at 5 minutes, +0.0216 [+0.0131, +0.0302]. ETH, SOL
and XRP were ties at small n. Model trades lost: BTC -28.6% at 30 minutes and -59.0% at 5 minutes, both with ranges
below zero. That matches the earlier KXBTCD finding that Kalshi beat a spot model at every horizon.

**Resting bids.** Printed-through fills lost on every coin: BTC -3.1% to -6.5%, ETH -2.6% to -13.8%, SOL -4.7% to
-18.0%, XRP -1.4% to -9.6%.

## Findings

1. **No edge that a taker or a maker can collect, measured with free data, in any of the 17 series:**
   - A coin flip costs the fee plus spread: 3.5-10% (n 280-1,935 per series).
   - The free-data volatility model never beat Kalshi's price: it was lower in 13 of 118 rows, never with a range
     below zero, and Kalshi was closer in 66 with a range above zero.
   - Resting bids lose once fills are counted honestly, in every series.
2. **Commodity and FX 15-minute near-certain strikes are fairly priced:** -1.5% to +1.3% (n 400-993).
3. **The S&P 500 and Nasdaq-100 hourly favourites are overpriced.**
   - The mid is 2-4 points above the win rate for S&P favourites at 70-90 cents (38 days, both halves, YES and NO
     alike).
   - Near-certain strikes lose -1.5% to -4.7% after the fee.
   - Favourites bought 3-10 minutes before the hour lose 8-10% (S&P, n 314-683, every range below zero).
   - It looks like a lasting feature of these markets, but it costs only the people who buy favourites. Collecting it
     means buying the cheap side. At the ask that returned +7.6% to +14.4% (S&P, 4-10 minutes before the hour, most
     ranges spanning zero), varied from minute to minute, and lost badly at 1 minute. As a resting bid it lost.
4. **The gold late-window lead (+11% to +43% in cells found after looking) did not replicate** on eight other 15-minute
   series; treat it as chance.
5. **Crypto near-certain strikes 5-30 minutes before the 17:00 close won 455 of 456 (+~2%).** These are a few dozen
   effectively independent days, the 60-minute rows failed more than priced, and quotes inside 6 cents are rare.
   Can't tell.

Cells looked at: 1,958 taker and 1,966 resting-bid cells in the scan, 118 model rows, 160 post-hoc gold cells, 32
replication cells, 72 late-index cells and 64 resting-bid cells by band. Single passes are expected by chance (the
null run gives 17-28 of 1,958).

## Caveats

- The sample is one falling stretch of seven weeks (four for most 15-minute series). Every series was sampled in the
  same November-December window, so these are not independent tests of a lasting market feature.
- Quotes are 1-minute candle closes, not the book at the instant of trading, and the history has no sizes at the ask.
- Live depth could be read only on crypto. Today's books (2026-12-25) are a holiday's: the commodity, FX and index
  markets were closed. Near-the-money KXETHD and KXBTC markets showed a median 546 and 408 contracts at the best ask.
- Volume instead: a KXGOLD15M window trades a median 500,000 contracts, about 40,000 of them in the minute ending
  2 minutes before close. A KXINXU hourly event trades about 147,000 in its last hour, and a strike near 70-95 cents
  ~1,400 in its last 30 minutes. At small stakes size is not the constraint; price is.
- The free underlying prices are proxies (futures for spot, Yahoo FX for Pyth FX, Coinbase for CF Benchmarks). The FX
  model is handicapped most. Kalshi's market makers see the real settlement feeds.
- Many cells were looked at (counted under Findings), so single cells that clear a 90% range are expected by chance.
- To save requests, crypto and the Nasdaq-100 were sampled at one or two close hours a day. The S&P daily range and
  the crypto hourly series have few quotes inside a 6-cent spread.
- Fees are per contract here. The exchange rounds the fee up per order, which costs more on small orders.

## What trading would need

**Nothing here earns its keep as it stands.** A taker pays the fee plus the spread, the free-data model never beat
Kalshi's price, and resting bids lose once fills are counted honestly.

**The one structural observation is the S&P and Nasdaq-100 hourly favourites priced 2-4 points too dear.** To use it:

1. **A forward test of the cheap side 4-10 minutes before the hour, at the ask, with fixed rules.** Kalshi keeps ~55
   days, so the same download in five or six weeks gives a fresh, non-overlapping sample: rerun `fetch.py KXINXU close
   ...` and `late_index.py`.
2. **Real book depth at those moments.** The free candles have no sizes, and the markets were closed today.
3. **Better data for resting orders.** Making the trade as a maker would need queue-position and trade-print data,
   because the fills seen here are the bad ones.
4. **For the commodity/FX/crypto windows, the real settlement feeds** (Pyth, CF Benchmarks) in place of
   Yahoo/Coinbase. Even then, Kalshi's price already matched a model built on the proxies.

## Files (run from the project folder)

- `fetch.py SERIES 15m|close [SPAN] [MIN_VOL] [HOURS] [DAY_STEP]`, `fetch_multi.py DAYS SERIES...` (15-minute series
  batched together), `fetch_events.py SERIES HOUR FIRST LAST` (one close hour a day): Kalshi markets and 1-minute
  candles into `data/`. `fetch_all.sh` and `fetch_rest.sh` are the download queues as run.
- `underlying.py` (Yahoo and Coinbase 5-minute bars), `underlying_1m.py` (Yahoo 1-minute), `coinbase_1m.py`.
- Analysis:
  - `analyze.py SERIES UNDERLYING[:1m] 15m|strike H,...` -> `out/SERIES[_1m].txt|json` (all tables).
  - `scan.py` -> `out/SCAN.txt` (cross-series summary); `null_scan.py` (cells passing by chance, `out/NULL.txt`);
    `tables.py model|near|maker` (the tables above).
  - `late.py` (gold lead and its replication, `out/late_*.txt`).
  - `calib.py SERIES H,H,...` (mid calibration by spread and quote age).
  - `late_index.py` (index hourly, minute by minute, `out/LATE_INDEX.txt`).
  - `underdog_maker.py` (printed-through resting bids by band, `out/UNDERDOG_MAKER.txt`).
  - `settlement.py` (which minute a 15-minute market settles on); `depth.py SERIES` (live book depth).
- `analyze_all.sh` reruns the main analyses from the downloaded data. `late_index.py`, `underdog_maker.py` and
  `calib.py` are run separately.
