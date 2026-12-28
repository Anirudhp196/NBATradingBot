"""Do base rates predict mention markets better than Kalshi's pre-event price?

Run from the project folder:  python3 research/sweep/mentions/baserate.py > research/sweep/mentions/baserate.txt
Needs markets.json.gz, milestones.json.gz, candles.jsonl, and for the transcript test dcpd.jsonl.gz. No network.

Two base rates for a market "Will <speaker> say <word> during <event>":
  1. Kalshi history: share of the same speaker's earlier Kalshi events (same series family, scheduled start before this
     one) that listed the same word and settled YES. Needs 3+ earlier listings.
  2. Transcripts (Trump live events only): share of Trump's spoken documents in govinfo's Daily Compilation of
     Presidential Documents dated in the 60 days before the event (1,500+ words of his own speech) that contain the
     word by Kalshi's rule (exact word or its plural / possessive; "A / B" = either). Needs 5+ documents. A second
     variant uses only documents of the same kind of event (rally, interview, press, address, roundtable, remarks,
     read from the titles) in the 120 days before.
Compared on the same markets: Brier score of Kalshi's mid vs the base rate vs a blend fitted on the first half of the
events (by time) and scored on the second half; and the return of buying NO (YES) at the ask when the base rate is
10+ points below the bid (above the ask), with 90% ranges from resampling whole events.
"""
import collections
import datetime as dt
import gzip
import json
import math
import os
import random
import re
import sys

sys.path.insert(0, "research/sweep")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as K
import analyze as A
from groups import group

HERE = os.path.join("research", "sweep", "mentions")
HORIZONS = ("S-1h", "S-5min")
FAMILY = {"KXTRUMPMENTION": "trump", "KXTRUMPMENTIONB": "trump", "KXPRESMENTION": "trump", "KXDJTJOINTSESSION": "trump"}
MIN_PRIOR = 3
GAP = 0.10


def norm(w):
    return re.sub(r"\s+", " ", (w or "").strip().lower())


def pattern(word):
    alts = [a.strip() for a in re.split(r"\s*/\s*", word or "") if a.strip()]
    pats = []
    for a in alts:
        a = re.escape(a.lower()).replace(r"\ ", r"[\s\-]+")
        pats.append(r"(?<![a-z0-9])" + a + r"(?:s|es|'s|s'|’s)?(?![a-z0-9])")
    return re.compile("|".join(pats)) if pats else None


def brier(ps, ys):
    return sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ys)


def logit(p):
    p = min(max(p, 0.01), 0.99)
    return math.log(p / (1 - p))


def fit2(X, y, iters=300, lr=0.5):
    """Logistic regression y ~ a + b*x1 + c*x2 by gradient descent (tiny problem, no numpy)."""
    w = [0.0, 1.0, 0.0]
    n = len(y)
    for _ in range(iters):
        g = [0.0, 0.0, 0.0]
        for (x1, x2), t in zip(X, y):
            p = 1 / (1 + math.exp(-(w[0] + w[1] * x1 + w[2] * x2)))
            for j, v in enumerate((1.0, x1, x2)):
                g[j] += (p - t) * v
        w = [wj - lr * gj / n for wj, gj in zip(w, g)]
    return w


def pred(w, x1, x2):
    return 1 / (1 + math.exp(-(w[0] + w[1] * x1 + w[2] * x2)))


def boot_roi(rows, boot=1000, seed=5):
    rnd = random.Random(seed)
    g = collections.defaultdict(list)
    for r in rows:
        g[r["group"]].append(r)
    keys = list(g)
    sims = []
    for _ in range(boot):
        s = [r for k in rnd.choices(keys, k=len(keys)) for r in g[k]]
        c = sum(r["cost"] for r in s)
        sims.append((sum(r["win"] for r in s) - c) / c)
    sims.sort()
    c = sum(r["cost"] for r in rows)
    return (sum(r["win"] for r in rows) - c) / c, sims[int(0.05 * boot)], sims[int(0.95 * boot) - 1], len(keys)


def compare(rows, label):
    """rows: dicts with mid, base, y, legs (the four K.legs rows), when, event."""
    if len(rows) < 30:
        print(f"  {label}: only {len(rows)} markets, skipped")
        return
    rows = sorted(rows, key=lambda r: r["when"])
    cut = rows[len(rows) // 2]["when"]
    tr = [r for r in rows if r["when"] < cut]
    te = [r for r in rows if r["when"] >= cut]
    ys = [r["y"] for r in rows]
    print(f"  {label}: {len(rows)} markets, {len({r['event'] for r in rows})} events, YES rate {sum(ys) / len(ys):.3f}, "
          f"mean mid {sum(r['mid'] for r in rows) / len(rows):.3f}, mean base {sum(r['base'] for r in rows) / len(rows):.3f}")
    print(f"    Brier, all: Kalshi mid {brier([r['mid'] for r in rows], ys):.4f}   base rate {brier([r['base'] for r in rows], ys):.4f}")
    if len(tr) >= 30 and len(te) >= 30:
        w = fit2([(logit(r["mid"]), logit(r["base"])) for r in tr], [r["y"] for r in tr])
        yt = [r["y"] for r in te]
        print(f"    second half (n {len(te)}): Kalshi mid {brier([r['mid'] for r in te], yt):.4f}   base {brier([r['base'] for r in te], yt):.4f}"
              f"   blend fitted on first half {brier([pred(w, logit(r['mid']), logit(r['base'])) for r in te], yt):.4f}"
              f"   (weights: const {w[0]:+.2f}, logit mid {w[1]:+.2f}, logit base {w[2]:+.2f})")
    # trading rules
    for name, side, cond in (("NO taker when base < bid - %.2f" % GAP, "NO taker", lambda r: r["base"] < r["bid"] - GAP),
                             ("YES taker when base > ask + %.2f" % GAP, "YES taker", lambda r: r["base"] > r["ask"] + GAP),
                             ("NO taker, all (reference)", "NO taker", lambda r: True),
                             ("YES taker, all (reference)", "YES taker", lambda r: True)):
        sel = [l for r in rows if cond(r) for l in r["legs"] if l["side"] == side]
        if len(sel) < 10:
            print(f"    {name:38} n {len(sel)}")
            continue
        roi, lo, hi, ne = boot_roi(sel)
        h1 = [l for l in sel if l["when"] < cut]
        h2 = [l for l in sel if l["when"] >= cut]
        f = lambda s: (sum(x["win"] for x in s) - sum(x["cost"] for x in s)) / sum(x["cost"] for x in s) if s else float("nan")
        print(f"    {name:38} n {len(sel):5} events {ne:4}  avg px {sum(l['price'] for l in sel) / len(sel):.3f}  "
              f"won {sum(l['win'] for l in sel) / len(sel):.3f}  return {100 * roi:+6.1f}% [{100 * lo:+.1f}, {100 * hi:+.1f}]  "
              f"halves {100 * f(h1):+.1f}% / {100 * f(h2):+.1f}%")


def main():
    with gzip.open(os.path.join(HERE, "markets.json.gz"), "rt") as f:
        M = json.load(f)
    with gzip.open(os.path.join(HERE, "milestones.json.gz"), "rt") as f:
        ML = json.load(f)
    ev_time = {}
    for m in M:
        s = (ML.get(m["event"]) or {}).get("start")
        ev_time[m["event"]] = s if s else min(ev_time.get(m["event"], 1e12), m["close"])
    hist = collections.defaultdict(list)          # (family, word) -> [(event time, event, result)]
    for m in M:
        fam = FAMILY.get(m["series"], m["series"])
        hist[(fam, norm(m["word"]))].append((ev_time[m["event"]], m["event"], m["result"]))

    def kalshi_base(m, t):
        fam = FAMILY.get(m["series"], m["series"])
        prior = {}
        for te, e, y in hist[(fam, norm(m["word"]))]:
            if te < t - 3600 and e != m["event"]:
                prior[e] = max(prior.get(e, 0), y)
        return len(prior), (sum(prior.values()) / len(prior)) if prior else None

    # Kalshi-history base rate with no prices: how well does it predict on its own, across every market?
    print("Kalshi-history base rate alone, all settled markets with 3+ earlier listings of the word by the same speaker")
    allb = collections.defaultdict(list)
    for m in M:
        g = group(m["series"])
        if g in ("other", "trump_window"):
            continue
        n, b = kalshi_base(m, ev_time[m["event"]])
        if n >= MIN_PRIOR:
            allb[g].append((b, m["result"]))
    for g, v in sorted(allb.items()):
        ys = [y for _, y in v]
        bins = collections.defaultdict(list)
        for b, y in v:
            bins[min(int(b * 5), 4)].append(y)
        cal = "  ".join(f"{20 * k}-{20 * k + 20}%: {100 * sum(x) / len(x):.0f}% (n {len(x)})" for k, x in sorted(bins.items()))
        print(f"  {g:13} n {len(v):6}  Brier {brier([b for b, _ in v], ys):.4f}  YES rate {sum(ys) / len(ys):.3f}  | {cal}")

    rows = A.load()
    legs, _, _ = A.build(rows)
    by_tk = {m["ticker"]: m for m in rows}
    print()
    print("Kalshi-history base rate vs Kalshi's price, same markets (candle sample), spread <= 6c")
    for h in HORIZONS:
        per = collections.defaultdict(list)
        for l in legs.get(h, []):
            per[l["ticker"]].append(l)
        out = collections.defaultdict(list)
        for tk, ls in per.items():
            m = by_tk[tk]
            if m["group"] == "trump_window":
                continue
            n, b = kalshi_base(m, m["start"])
            if n < MIN_PRIOR:
                continue
            yl = [l for l in ls if l["side"] == "YES taker"][0]
            nl = [l for l in ls if l["side"] == "NO taker"][0]
            r = dict(mid=yl["mid"], bid=1 - nl["price"], ask=yl["price"], base=min(max(b, 0.02), 0.98), y=m["result"],
                     legs=ls, when=m["start"], event=m["event"])
            out["ALL"].append(r)
            out[m["group"]].append(r)
        print(f" horizon {h}")
        for g in ["ALL"] + sorted(k for k in out if k != "ALL"):
            compare(out[g], g)

    path = os.path.join(HERE, "dcpd.jsonl.gz")
    if not os.path.exists(path):
        print("\n(no dcpd.jsonl.gz: transcript test skipped)")
        return
    docs = []
    with gzip.open(path, "rt") as f:
        for l in f:
            d = json.loads(l)
            if d["kind"] != "other" and d["words"] >= 1500:
                d["day"] = dt.date.fromisoformat(d["date"])
                d["low"] = d["text"].lower()
                docs.append(d)
    docs.sort(key=lambda d: d["day"])
    print()
    print(f"Transcript base rate (govinfo DCPD, {len(docs)} spoken documents of 1,500+ words of Trump's speech, "
          f"{docs[0]['date'] if docs else '-'} to {docs[-1]['date'] if docs else '-'})")
    hits = {}

    def present(word, d):
        k = (norm(word), d["id"])
        if k not in hits:
            pat = pattern(word)
            hits[k] = bool(pat and pat.search(d["low"]))
        return hits[k]

    def doc_base(word, day, kind=None):
        """Share of prior documents containing the word: same kind of event in the 120 days before (5+ documents),
        else every spoken document in the 60 days before. Returns (n documents, share, which)."""
        if kind:
            ds = [d for d in docs if d["kind"] == kind and day - dt.timedelta(days=120) <= d["day"] < day]
            if len(ds) >= 5:
                return len(ds), sum(present(word, d) for d in ds) / len(ds), "kind"
        ds = [d for d in docs if day - dt.timedelta(days=60) <= d["day"] < day]
        if len(ds) < 5:
            return len(ds), None, None
        return len(ds), sum(present(word, d) for d in ds) / len(ds), "all"

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from pull_dcpd import kind as doc_kind

    def ev_kind(title):
        k = doc_kind(re.sub(r"^What will (Donald )?Trump say (during|at|in) ", "", title or "", flags=re.I))
        return None if k == "other" else k

    title = {m["event"]: m["title"] for m in M}
    for variant in ("all", "kind"):
        print(f" variant: {'every spoken document, 60 days before' if variant == 'all' else 'same kind of event (rally, interview, press, address, roundtable, remarks), 120 days before; else every document, 60 days'}")
        v = []
        for m in M:
            if group(m["series"]) != "trump_live":
                continue
            day = dt.datetime.fromtimestamp(ev_time[m["event"]], dt.timezone(dt.timedelta(hours=-5))).date()
            n, b, _ = doc_base(m["word"], day, ev_kind(title[m["event"]]) if variant == "kind" else None)
            if b is not None:
                v.append((b, m["result"]))
        if v:
            ys = [y for _, y in v]
            bins = collections.defaultdict(list)
            for b, y in v:
                bins[min(int(b * 5), 4)].append(y)
            print(f"  alone, every Trump live market: n {len(v)}  Brier {brier([b for b, _ in v], ys):.4f}  | " +
                  "  ".join(f"{20 * k}-{20 * k + 20}%: {100 * sum(x) / len(x):.0f}% (n {len(x)})" for k, x in sorted(bins.items())))
        for h in HORIZONS:
            per = collections.defaultdict(list)
            for l in legs.get(h, []):
                per[l["ticker"]].append(l)
            out = []
            for tk, ls in per.items():
                m = by_tk[tk]
                if m["group"] != "trump_live":
                    continue
                day = dt.datetime.fromtimestamp(m["start"], dt.timezone(dt.timedelta(hours=-5))).date()
                n, b, _ = doc_base(m["word"], day, ev_kind(title.get(m["event"])) if variant == "kind" else None)
                if b is None:
                    continue
                yl = [l for l in ls if l["side"] == "YES taker"][0]
                nl = [l for l in ls if l["side"] == "NO taker"][0]
                out.append(dict(mid=yl["mid"], bid=1 - nl["price"], ask=yl["price"], base=min(max(b, 0.02), 0.98),
                                y=m["result"], legs=ls, when=m["start"], event=m["event"]))
            print(f"  horizon {h}")
            compare(out, "trump_live, transcript base")


if __name__ == "__main__":
    main()
