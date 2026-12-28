"""Scan std_cells.json for cells that pass the sweep's bar: 90% range excludes zero, both halves agree in sign with the
whole, 30+ events. Prints how many cells were looked at, so the hits can be read against chance.
Run from the project folder after std_table.py: python3 research/sweep/entertainment/scan_cells.py
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    with open(os.path.join(HERE, "std_cells.json")) as f:
        cells = json.load(f)
    ok = []
    for c in cells:
        ci = c.get("ci90")
        if not ci or c["groups"] < 30 or c["half1"] is None or c["half2"] is None:
            continue
        if ci[0] > 0 and c["half1"] > 0 and c["half2"] > 0:
            ok.append(c)
        elif ci[1] < 0 and c["half1"] < 0 and c["half2"] < 0:
            ok.append(c)
    elig = [c for c in cells if c["groups"] >= 30]
    print(f"cells: {len(cells)}; with 30+ events: {len(elig)}; passing (range excludes 0, halves agree): {len(ok)}")
    print(f"  of which positive: {sum(c['roi'] > 0 for c in ok)}  (taker {sum(c['roi'] > 0 and 'taker' in c['side'] for c in ok)},"
          f" maker upper bound {sum(c['roi'] > 0 and 'maker' in c['side'] for c in ok)})")
    for c in sorted(ok, key=lambda c: (c["type"], c["horizon"], c["side"], c["band"])):
        if c["roi"] > 0:
            print(f"  + {c['type']:30} {c['horizon']:>3} {c['side']:9} {c['band']}  n {c['n']:5} events {c['groups']:4}  won {100 * c['win_rate']:5.1f}% at {c['avg_price']:.3f}"
                  f"  return {100 * c['roi']:+6.1f}% [{100 * c['ci90'][0]:+.1f}, {100 * c['ci90'][1]:+.1f}]  halves {100 * c['half1']:+.1f} / {100 * c['half2']:+.1f}")


if __name__ == "__main__":
    main()
