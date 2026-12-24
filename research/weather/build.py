"""Step 2c/3b: one row per (market, fixed quote time) -> rows.json
Quote times are local wall-clock at the station's city: D-1 11:00, D-1 20:00, D 08:00, D 12:00, D 16:00, D 19:00, D 21:00.
Quote = close of the last hourly candle ending at or before that time (and after listing).
NBM = latest NBS run (00/06/12/18Z) with runtime + 2 h <= quote time (assumed publication lag)."""
import json, datetime as dt, collections, sys
from zoneinfo import ZoneInfo
sys.path.insert(0, '.')
from download import CITIES
from fetch_wx import nbs, cli

UTC = dt.timezone.utc
TIMES = [('D-1 11:00', -1, 11), ('D-1 20:00', -1, 20), ('D 08:00', 0, 8), ('D 12:00', 0, 12),
         ('D 16:00', 0, 16), ('D 19:00', 0, 19), ('D 21:00', 0, 21)]
NBM_LAG = 2 * 3600
ts = lambda s: int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp())
MON = {m: i + 1 for i, m in enumerate('JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split())}


def ev_date(ev):
    s = ev.split('-')[1]
    return dt.date(2000 + int(s[:2]), MON[s[2:5]], int(s[5:7]))


def bounds(m):
    st, f, c = m['strike_type'], m['floor_strike'], m['cap_strike']
    if st == 'less':
        return (-99.0, c - 0.5)
    if st == 'greater':
        return (f + 0.5, 199.0)
    return (f - 0.5, c + 0.5)


def nbm_index(st):
    """runtime_ts -> {target_date: (txn, xnd)} for daytime maxima (column at 00Z of the next day)."""
    out = collections.defaultdict(dict)
    for r in nbs(st):
        if not r['txn'] or not r['ftime'].endswith('00:00:00'):
            continue
        ft = dt.datetime.fromisoformat(r['ftime']).replace(tzinfo=UTC)
        if ft.hour != 0:
            continue
        rt = int(dt.datetime.fromisoformat(r['runtime']).replace(tzinfo=UTC).timestamp())
        out[rt][(ft - dt.timedelta(days=1)).date()] = (float(r['txn']), float(r['xnd']) if r['xnd'] else None)
    return dict(sorted(out.items()))


def main():
    settled = json.load(open('settled.json'))
    hist = json.load(open('settled_hist.json'))
    candles = json.load(open('candles.json'))
    rows = []
    for s, (st, tzn, lat, lon) in CITIES.items():
        tz = ZoneInfo(tzn)
        nb = nbm_index(st)
        nb_rts = list(nb)
        clid = {r['valid']: r for r in cli(st)['results']}
        for m in settled[s] + hist[s]:
            if m['result'] not in ('yes', 'no'):
                continue
            D = ev_date(m['event_ticker'])
            lo, hi = bounds(m)
            ev = m.get('expiration_value')
            try:
                ev = float(ev)
            except (TypeError, ValueError):
                ev = None   # a few markets carry the bracket label; the CLI value is used instead
            cs = candles.get(m['ticker']) or []
            op = ts(m['open_time']); cl = ts(m['close_time'])
            c = clid.get(str(D))
            base = dict(series=s, date=str(D), ticker=m['ticker'], lo=lo, hi=hi, y=1 if m['result'] == 'yes' else 0,
                        settle=ev, cli=(c or {}).get('high'), vol=float(m.get('volume_fp') or 0))
            for lab, dd, hh in TIMES:
                T = int(dt.datetime.combine(D + dt.timedelta(days=dd), dt.time(hh), tz).timestamp())
                if T <= op or T > cl:
                    continue
                prev = [k for k in cs if op < k[0] <= T]
                if not prev:
                    continue
                q = prev[-1]
                later = [k for k in cs if T < k[0] <= cl]
                bid, ask = q[1], q[2]
                # resting YES bid at the best bid: definitely filled if a later trade printed below it,
                # possibly filled if one printed at it.  Same for a NO bid at 1-ask (= YES offer at ask).
                pl = [k[5] for k in later if k[5] is not None]
                ph = [k[6] for k in later if k[6] is not None]
                row = dict(base, t=lab, T=T, bid=bid, ask=ask,
                           yfill_strict=bool(bid and pl and min(pl) < bid - 1e-9),
                           yfill_touch=bool(bid and pl and min(pl) <= bid + 1e-9),
                           nfill_strict=bool(ask and ask < 1 and ph and max(ph) > ask + 1e-9),
                           nfill_touch=bool(ask and ask < 1 and ph and max(ph) >= ask - 1e-9))
                rts = [r for r in nb_rts if r + NBM_LAG <= T and D in nb[r]]
                if rts:
                    rt = rts[-1]
                    row['nbm'], row['xnd'] = nb[rt][D]
                    row['nbm_rt'] = rt
                rows.append(row)
    json.dump(rows, open('rows.json', 'w'))
    print('rows', len(rows), 'markets', len(set(r['ticker'] for r in rows)),
          'city-days', len(set((r['series'], r['date']) for r in rows)))


if __name__ == '__main__':
    main()
