"""The owner's matchup parlays (bot/matchup.py): line choice, parlay choice, usage and
defence ranks from box scores, and scoring. No network."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import matchup as M  # noqa: E402


def player(aid, name, team, mins, fga, pts=20, reb=5, ast=5):
    return {"id": aid, "name": name, "starter": True, "min": mins, "pts": pts, "reb": reb, "ast": ast, "tpm": 1,
            "fga": fga, "fta": 2, "tov": 2}


def game(date, home, away, hp, ap):
    team = lambda abbr, ps: {"team": abbr, "fga": 85, "fta": 20, "tov": 14, "team_min": 240, "players": ps}
    return {"id": date + home, "date": date, "teams": [team(away, ap), team(home, hp)]}


class LineChoice(unittest.TestCase):
    def test_highest_line_that_clears_season_and_h2h(self):
        lines = [{"k": 20}, {"k": 25}, {"k": 30}]
        season = [30, 31, 28, 26, 33, 35, 27, 29, 40, 22]          # 30+ in 5/10, 25+ in 9/10, 20+ in 10/10
        self.assertEqual([x["k"] for x in M.pick_line(lines, season, [])], [25, 20])
        self.assertEqual([x["k"] for x in M.pick_line(lines, season, [24, 30])], [20])   # h2h rules out 25+
        self.assertIsNone(M.pick_line(lines, season, [])[0]["h2h_hit"])                 # no h2h: season only

    def test_parlay_best_season_rate_first(self):
        leg = lambda ref, gid, hit, price: {"ref": ref, "game_id": gid, "season_hit": hit, "price": price, "label": ref}
        legs = [leg("a", 1, 0.95, 0.90), leg("b", 1, 0.97, 0.92), leg("c", 2, 0.92, 0.88),
                leg("d", 3, 0.91, 0.90), leg("e", 4, 0.90, 0.85)]
        self.assertEqual([l["ref"] for l in M.choose(legs)], ["b", "a", "c"])           # same game allowed
        self.assertEqual([l["ref"] for l in M.choose(legs, one_per_game=True)], ["b", "c", "d"])
        self.assertEqual(M.choose([legs[0]]), [])                                        # one leg: no parlay


class SeasonFacts(unittest.TestCase):
    def test_top_usage_and_worst_defence(self):
        pos = {"star": "PG", "role": "PG", "other": "PG"}
        games = []
        for d in range(1, 10):
            date = f"2026-11-{d:02d}"
            # AAA's star takes most shots; BBB lets PGs score more than CCC does.
            games.append(game(date, "AAA", "BBB", [player("1", "Star", "AAA", 34, 22), player("2", "Role", "AAA", 30, 8)],
                              [player("3", "Other", "BBB", 30, 10, pts=10)]))
            games.append(game(date, "CCC", "DDD", [player("4", "Other", "CCC", 30, 10, pts=5)],
                              [player("5", "Other", "DDD", 30, 10, pts=40)]))
        F = M.season_facts(games, "2026-12-01", pos)
        self.assertEqual(F["top"]["AAA"], "1")
        # PRA allowed to PGs a game: BBB 60 (AAA's two), CCC 50, AAA 20, DDD 15; 1 = worst defence
        self.assertEqual([F["rank"]["PG"][t] for t in ("BBB", "CCC", "AAA", "DDD")], [1, 2, 3, 4])
        self.assertEqual(len(F["hist"]["1"]), 9)
        self.assertEqual(M.season_facts(games, "2026-11-01", pos)["top"], {})              # nothing before day one

    def test_bref_rows_parsed(self):
        html = ('<tr><td data-stat="name_display" csk="x"><a href="/p">Nikola Jokić</a></td><td data-stat="pos" >C</td></tr>'
                '<tr><td data-stat="name_display">League Average</td><td data-stat="pos"></td></tr>')
        self.assertEqual(M.parse_bref(html), {"nikolajokic": "C"})


class Scoring(unittest.TestCase):
    def test_parlay_and_legs_settle_from_box_scores(self):
        leg = lambda aid, gid, k: {"player": aid, "aid": aid, "game_id": gid, "stat": "PRA", "k": k, "price": 0.9,
                                   "ref": f"r{aid}", "label": aid, "game": gid, "start": "x"}
        b = {"day": "2026-12-23", "checked": [], "notes": [], "legs": [leg("1", "g1", 30), leg("2", "g2", 30)]}
        b["parlay"] = b["legs"]
        rows = M.entries(b, 0)
        self.assertEqual([r["kind"] for r in rows], ["night", "parlay", "leg", "leg"])
        self.assertTrue(all(r["in_parlay"] for r in rows if r["kind"] == "leg"))
        box = {"g1": {"final": True, "teams": [{"players": [{"id": "1", "pts": 25, "reb": 5, "ast": 5}]}]},
               "g2": {"final": True, "teams": [{"players": [{"id": "2", "pts": 10, "reb": 5, "ast": 5}]}]}}
        path = os.path.join(tempfile.mkdtemp(), "m.json")
        M.safe.save(rows, path)
        out = M.settle(path, fetch=box.get)
        by_kind = {(r["kind"], r["legs"][0]["aid"] if r["kind"] == "leg" else ""): r for r in out if r["kind"] != "night"}
        self.assertEqual(by_kind[("parlay", "")]["status"], "lost")                         # player 2 had 20
        self.assertEqual(by_kind[("leg", "1")]["status"], "won")
        self.assertEqual(by_kind[("leg", "2")]["status"], "lost")
        s = M.summary(out)
        self.assertEqual((s["nights"], s["parlay"]["settled"], s["leg"]["won"], s["leg"]["settled"]), (1, 1, 1, 2))


if __name__ == "__main__":
    unittest.main()
