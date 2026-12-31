"""Kalshi college basketball winner and spread markets matched to ESPN games, with pre-tip quotes (see PLAN.md).

Steps (each resumable; every Kalshi response is cached by research/sweep/common.py):
  markets  settled KXNCAAMBGAME / KXNCAAMBSPREAD (historical + recent) -> data/k_GAME.json, data/k_SPREAD.json
  match    each Kalshi game event to an ESPN game in data/games.json -> data/matched.json
  winner   1-minute candles of the home team's winner market, 6 h before tip to tip -> data/q_winner.json
  spread   the 2 spread strikes nearest the line implied by Kalshi's own winner mid (11 * inv_Phi(mid)) -> data/q_spread.json

Quote = YES bid and ask of the last 1-minute candle ending at or before tip - 1 h ("q60") and tip - 5 min ("q5").
Reads only, public endpoints, no key.

Run from the project folder:  python3 research/ncaamb_ratings/pull_kalshi.py [markets|match|winner|spread|all]
"""
import collections
import datetime as dt
import json
import os
import re
import statistics
import sys
import time

sys.path.insert(0, "research/sweep")
import common as K  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
MAX_CLOSE = int(K.ts("2026-12-30T13:00:00Z"))
KEEP = ["ticker", "event_ticker", "open_time", "occurrence_datetime", "close_time", "result", "settlement_value_dollars",
        "yes_sub_title", "floor_strike", "volume_fp", "_hist"]
H = 3600
LINE_SIGMA = 11.0          # only to choose which spread strikes to price (PLAN.md); never tuned


def path(name):
    return os.path.join(DATA, name)


def load(name, default=None):
    p = path(name)
    return json.load(open(p)) if os.path.exists(p) else default


def save(name, obj):
    json.dump(obj, open(path(name) + ".tmp", "w"))
    os.replace(path(name) + ".tmp", path(name))


# ---------- markets ----------

def markets():
    for s in ("GAME", "SPREAD"):
        if os.path.exists(path(f"k_{s}.json")):
            continue
        ms = K.settled("KXNCAAMB" + s, max_close_ts=MAX_CLOSE, hist=True)
        ms = [{k: m.get(k) for k in KEEP} for m in ms if m.get("result") in ("yes", "no")]
        save(f"k_{s}.json", ms)
        print(s, len(ms), "markets,", len({m["event_ticker"] for m in ms}), "events", flush=True)


# ---------- matching ----------

def norm(s):
    s = (s or "").lower().replace("&", "and").replace("saint ", "st ").replace("st. ", "st ")
    s = re.sub(r"[.\-()'’]", "", s)
    s = s.replace("state", "st")
    return re.sub(r"\s+", " ", s).strip()


def names(t):
    return {norm(t.get(k)) for k in ("loc", "short", "name")} - {""}


def side_score(abbr, kname, t):
    """2 = same abbreviation or the same name (also without a bracketed part, "Miami (FL)"); 1 = close name
    (difflib 0.6+, or one name's words inside the other's); 0 otherwise."""
    import difflib
    tn = names(t)
    bare = norm(re.sub(r"\(.*?\)", "", kname or ""))
    if abbr == (t.get("abbr") or "").upper() or kname in tn or bare in tn:
        return 2
    for n in tn:
        if difflib.SequenceMatcher(None, kname, n).ratio() >= 0.6:
            return 1
        a, b = set(kname.split()), set(n.split())
        if a and b and (a <= b or b <= a):
            return 1
    return 0


def et_date(t):
    return (dt.datetime.fromtimestamp(t, dt.timezone.utc) - dt.timedelta(hours=5)).strftime("%Y%m%d")


def ticker_date(suffix):
    return dt.datetime.strptime(suffix[:7], "%y%b%d").strftime("%Y%m%d")


def match():
    games = load("games.json")
    by_date = collections.defaultdict(list)
    for g in games:
        by_date[g["date"]].append(g)
    evs = collections.defaultdict(list)
    for m in load("k_GAME.json"):
        evs[m["event_ticker"]].append(m)
    out, how, miss = {}, collections.Counter(), []
    for ev, mm in evs.items():
        suffix = ev.split("-", 1)[1]
        try:
            d0 = ticker_date(suffix)
        except ValueError:
            how["bad ticker"] += 1
            continue
        code = suffix[7:]
        teams = {m["ticker"].rsplit("-", 1)[1]: m for m in mm}      # abbr -> market
        kn = {a: norm(m.get("yes_sub_title")) for a, m in teams.items()}
        cands = []
        base = dt.datetime.strptime(d0, "%Y%m%d")
        for off in (0, -1, 1):
            for g in by_date.get((base + dt.timedelta(days=off)).strftime("%Y%m%d"), []):
                ha, aa = (g["home"]["abbr"] or "").upper(), (g["away"]["abbr"] or "").upper()
                home_ab = None
                if aa + ha == code and set(teams) <= {aa, ha}:
                    home_ab, why, sc = ha, "abbr", 5
                elif ha + aa == code and set(teams) <= {aa, ha}:
                    home_ab, why, sc = ha, "abbr reversed", 5
                elif len(kn) == 2:
                    (a1, n1), (a2, n2) = kn.items()
                    best = None
                    for x, y in ((a1, a2), (a2, a1)):          # x home, y away
                        s1 = side_score(x, kn[x], g["home"])
                        s2 = side_score(y, kn[y], g["away"])
                        if max(s1, s2) == 2 and min(s1, s2) >= 1 and (best is None or s1 + s2 > best[0]):
                            best = (s1 + s2, x)
                    if best:
                        home_ab, why, sc = best[1], "names" if best[0] == 4 else "one name exact, one close", best[0]
                if home_ab:
                    cands.append((off != 0, -sc, g, home_ab, why))
        if not cands:
            how["unmatched"] += 1
            miss.append((ev, list(kn.values())))
            continue
        cands.sort(key=lambda x: (x[0], x[1]))
        if len([c for c in cands if c[:2] == cands[0][:2]]) > 1:
            how["ambiguous"] += 1
            continue
        _, _, g, home_ab, why = cands[0]
        closes = [K.ts(m["close_time"]) for m in mm if m.get("close_time")]
        close = max(closes) if closes else None
        if close is None or close < g["tip"] + 30 * 60:          # closed before the game could have finished
            how["closed before tip"] += 1
            continue
        away_ab = [a for a in teams if a != home_ab]
        hm = teams.get(home_ab)
        res_home = None
        if hm:
            res_home = 1 if hm["result"] == "yes" else 0
        elif away_ab:
            res_home = 0 if teams[away_ab[0]]["result"] == "yes" else 1
        espn_home_won = 1 if g["hs"] > g["as"] else 0
        if res_home is not None and res_home != espn_home_won:
            how["result disagrees"] += 1
            continue
        how[why] += 1
        out[suffix] = {"espn": g["id"], "home_ab": home_ab, "away_ab": away_ab[0] if away_ab else None,
                       "home_mkt": hm["ticker"] if hm else None,
                       "away_mkt": teams[away_ab[0]]["ticker"] if away_ab else None,
                       "hist": bool((hm or teams[away_ab[0]]).get("_hist")), "tip": g["tip"], "season": g["season"],
                       "close": close}
    save("matched.json", out)
    print("matched", dict(how), flush=True)
    for ev, n in miss[:15]:
        print("  unmatched", ev, n)


# ---------- candles ----------

def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def summarize(cands, tip):
    def q(t):
        r = K.quote_at(cands, t)
        return list(r) if r else None
    vol = 0.0
    for c in cands or []:
        if c.get("end_period_ts", 0) <= tip:
            vol += _f(c.get("volume_fp", c.get("volume"))) or 0.0
    return {"q60": q(tip - H), "q5": q(tip - 300), "vol6h": round(vol, 2), "n": len(cands or [])}


def pull(jobs, outname, span):
    """jobs: [(ticker, tip, hist)]. Historical markets one a call; recent ones in batches sharing a tip."""
    got = load(outname, {})
    todo = [j for j in jobs if j[0] not in got]
    print(outname, len(jobs), "markets,", len(todo), "to pull", flush=True)
    t0, done = time.time(), 0
    recent = collections.defaultdict(list)
    for tk, tip, hist in todo:
        if hist:
            try:
                cs = K.hist_candles(tk, tip - span, tip, period=1)
            except Exception as e:          # one bad market should not stop the pull
                print("  fail", tk, e, flush=True)
                continue
            got[tk] = summarize(cs, tip)
            done += 1
            if done % 200 == 0:
                save(outname, got)
                print(f"  {done}/{len(todo)}  {time.time() - t0:.0f} s", flush=True)
        else:
            recent[tip].append(tk)
    for tip, tks in sorted(recent.items()):
        for i in range(0, len(tks), 20):
            part = tks[i:i + 20]
            try:
                cs = K.candles(part, tip - span, tip, period=1)
            except Exception as e:
                print("  fail batch", part[0], e, flush=True)
                continue
            for tk in part:
                got[tk] = summarize(cs.get(tk, []), tip)
            done += len(part)
        if done % 200 < 20:
            save(outname, got)
    save(outname, got)
    print(outname, "saved", len(got), f"{time.time() - t0:.0f} s", flush=True)
    return got


def winner():
    mt = load("matched.json")
    jobs = []
    for suf, e in mt.items():
        tk = e["home_mkt"] or e["away_mkt"]
        jobs.append((tk, e["tip"], e["hist"]))
    pull(jobs, "q_winner.json", 6 * H)


def inv_phi(p):
    return statistics.NormalDist().inv_cdf(p)


def spread():
    mt = load("matched.json")
    qw = load("q_winner.json", {})
    evs = collections.defaultdict(list)
    for m in load("k_SPREAD.json"):
        evs[m["event_ticker"].split("-", 1)[1]].append(m)
    jobs, chosen = [], {}
    for suf, e in mt.items():
        tk = e["home_mkt"] or e["away_mkt"]
        q = (qw.get(tk) or {}).get("q60")
        if not q or q[0] is None or q[1] is None or not (0 < q[0] < q[1] < 1):
            continue
        mid = (q[0] + q[1]) / 2
        if not e["home_mkt"]:
            mid = 1 - mid
        line = LINE_SIGMA * inv_phi(min(max(mid, 0.01), 0.99))
        opts = []
        for m in evs.get(suf, []):
            ab = re.sub(r"\d+$", "", m["ticker"].rsplit("-", 1)[1])
            L = m.get("floor_strike")
            if L is None or ab not in (e["home_ab"], e["away_ab"]):
                continue
            pos = L if ab == e["home_ab"] else -L          # threshold on the home margin
            opts.append((abs(pos - line), abs(L), m["ticker"], ab == e["home_ab"], L))
        opts.sort()
        for _, _, tk2, is_home, L in opts[:2]:
            chosen[tk2] = {"game": suf, "home_side": is_home, "L": L}
            jobs.append((tk2, e["tip"], e["hist"]))
    save("spread_chosen.json", chosen)
    pull(jobs, "q_spread.json", 65 * 60)


if __name__ == "__main__":
    step = (sys.argv[1:] or ["all"])[0]
    if step in ("markets", "all"):
        markets()
    if step in ("match", "all"):
        match()
    if step in ("winner", "all"):
        winner()
    if step in ("spread", "all"):
        spread()
