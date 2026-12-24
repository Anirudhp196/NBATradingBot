"""Download settled Kalshi tennis match-winner markets (trimmed) for the last N days.
Usage: python3 download_settled.py [days=92]  -> data/settled_{SERIES}.json"""
import sys, os, json, time, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tk import get, KALSHI, DATA

SERIES = ['KXATPMATCH', 'KXWTAMATCH', 'KXATPCHALLENGERMATCH', 'KXWTACHALLENGERMATCH',
          'KXITFMATCH', 'KXITFWMATCH']
KEEP = ['ticker', 'event_ticker', 'occurrence_datetime', 'expected_expiration_time', 'open_time',
        'close_time', 'created_time', 'result', 'settlement_value_dollars', 'volume_fp',
        'open_interest_fp', 'yes_sub_title', 'no_sub_title', 'last_price_dollars',
        'previous_yes_bid_dollars', 'previous_yes_ask_dollars', 'status']


def trim(m):
    d = {k: m.get(k) for k in KEEP}
    r = m.get('rules_primary') or ''
    g = re.search(r'match in the (.*)\.$', r.strip())
    d['where'] = g.group(1) if g else r[-120:]
    return d


def main():
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 92
    since = int(time.time()) - days * 86400
    for ser in (sys.argv[2:] or SERIES):
        out, cur, pages = [], '', 0
        while True:
            url = f"{KALSHI}/markets?series_ticker={ser}&status=settled&limit=1000&min_close_ts={since}" + (f"&cursor={cur}" if cur else '')
            d = get(url, ttl=6 * 3600)
            pages += 1
            out += [trim(m) for m in d.get('markets', [])]
            cur = d.get('cursor')
            if not cur or not d.get('markets'):
                break
        json.dump(out, open(os.path.join(DATA, f'settled_{ser}.json'), 'w'))
        print(ser, 'pages', pages, 'markets', len(out), 'events', len({m['event_ticker'] for m in out}), flush=True)


if __name__ == '__main__':
    main()
