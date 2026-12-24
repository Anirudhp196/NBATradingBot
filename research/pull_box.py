"""Add NBA regular-season box scores from ESPN to research/nba_box.json, with the DraftKings
spread/total ESPN keeps on each game page. Same code as the bot's copy (bot/box.py, which
keeps data/nba_box.json).
    python3 pull_box.py [START YYYYMMDD] [END YYYYMMDD]      (run from this folder)
With no dates it adds from the day after the newest saved game through yesterday."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bot import box  # noqa: E402


def day(s):
    return dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))


if __name__ == "__main__":
    args = sys.argv[1:]
    n = box.update("nba_box.json", start=day(args[0]) if args else None, end=day(args[1]) if len(args) > 1 else None)
    print(f"{n} games added to nba_box.json")
