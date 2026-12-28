"""Markdown tables for RESULTS.md from out/*.json (finance sweep, 2026-12-25).
Usage: python3 research/sweep/finance/tables.py model|near|maker"""
import glob
import json
import os
import sys

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
ORDER = ["KXGOLD15M", "KXWTI15M", "KXSILVER15M", "KXNATGAS15M", "KXCOPPER15M", "KXEURUSD15M", "KXUSDJPY15M",
         "KXGBPUSD15M", "KXINX15M", "KXINXU", "KXNASDAQ100U", "KXINX", "KXETHD", "KXBTC", "KXSOLD", "KXXRPD", "KXWTI"]


def load():
    S = {}
    for f in glob.glob(os.path.join(OUT, "KX*.json")):
        s = json.load(open(f))
        S[(s["series"], s["underlying"].endswith(":1m"))] = s
    return S


def pct(x):
    return f"{100 * x:+.1f}%"


def main(what):
    S = load()
    if what == "model":
        print("| Series | min | 5-min bars: n, Kalshi, model, model - Kalshi [90%] | 1-min bars: n, Kalshi, model, model - Kalshi [90%] | model trades (1-min bars) |")
        print("|---|---|---|---|---|")
        for name in ORDER:
            a, b = S.get((name, False)), S.get((name, True))
            if not a:
                continue
            for h in a["horizons"]:
                ba = a["horizons"][h].get("brier")
                bb = b["horizons"].get(h, {}).get("brier") if b else None
                mt = b["horizons"].get(h, {}).get("model_trade") if b else None
                fa = (f"{ba['n']}, {ba['kalshi']:.4f}, {ba['model']:.4f}, {ba['diff']:+.4f} [{ba['ci'][0]:+.4f}, {ba['ci'][1]:+.4f}]"
                      if ba else "-")
                fb = (f"{bb['n']}, {bb['kalshi']:.4f}, {bb['model']:.4f}, {bb['diff']:+.4f} [{bb['ci'][0]:+.4f}, {bb['ci'][1]:+.4f}]"
                      if bb else "-")
                ft = f"{pct(mt['roi'])} [{pct(mt['ci'][0])}, {pct(mt['ci'][1])}] n {mt['n']}" if mt else "-"
                print(f"| {name} | {h} | {fa} | {fb} | {ft} |")
    elif what == "near":
        print("| Series | min | n | days | won | avg ask | return after fee [90%] |")
        print("|---|---|---|---|---|---|---|")
        for name in ORDER:
            a = S.get((name, False))
            if not a:
                continue
            for h, hs in a["horizons"].items():
                nc = hs.get("near_certain")
                if nc and nc["n"] >= 20:
                    print(f"| {name} | {h} | {nc['n']} | {nc['groups']} | {100 * nc['won']:.1f}% | {100 * nc['avg_price']:.1f} | "
                          f"{pct(nc['roi'])} [{pct(nc['ci'][0])}, {pct(nc['ci'][1])}] |")
    elif what == "maker":
        print("| Series | printed-through rule (minute lows/highs), by horizon | last-trade rule, by horizon |")
        print("|---|---|---|")
        for name in ORDER:
            a = S.get((name, False))
            if not a:
                continue
            r1, r2 = [], []
            for h, hs in a["horizons"].items():
                m, mc = hs.get("maker_real"), hs.get("maker_real_close")
                if m:
                    r1.append(f"{h}: {pct(m['roi'])}")
                if mc:
                    r2.append(f"{h}: {pct(mc['roi'])}")
            print(f"| {name} | {'; '.join(r1)} | {'; '.join(r2)} |")


if __name__ == "__main__":
    main(sys.argv[1])
