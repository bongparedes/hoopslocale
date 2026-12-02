"""
Hoopslocale stat cards: run this file to make last night's cards.

    python make_cards.py                  -> last night (yesterday's date on this PC)
    python make_cards.py --date 2026-11-02 -> a specific US game date
    python make_cards.py --top 5          -> make 5 cards instead of 3
    python make_cards.py --scheduled      -> what the daily task uses (see run_scheduled.bat)
"""

import argparse
import json
import os
import shutil
import socket
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from card import make_card
from fetch_stats import top_performances, top_performances_from_boxes

OUTPUT = Path(__file__).parent / "output"
# The website's Top Performances section reads these (see publish_to_website below).
WEB_CARDS = Path(__file__).parent / "website" / "assets" / "cards"
WEB_DATA = Path(__file__).parent / "website" / "data" / "performances.json"
ALREADY_DONE = 2  # exit code for "nothing new to do", so the daily task doesn't pop open the folder


def main():
    parser = argparse.ArgumentParser(description="Make Hoopslocale stat cards.")
    parser.add_argument("--date", help="US game date as YYYY-MM-DD (default: yesterday)")
    parser.add_argument("--top", type=int, default=3, help="how many cards to make (default: 3)")
    parser.add_argument("--scheduled", action="store_true",
                        help="used by the daily task: wait for the internet, and skip nights that are already done")
    args = parser.parse_args()

    # In the Philippines, "last night's" NBA games are on yesterday's date.
    game_date = date.fromisoformat(args.date) if args.date else date.today() - timedelta(days=1)
    done_marker = OUTPUT / game_date.isoformat() / ".complete"

    if args.scheduled:
        if done_marker.exists() or website_has_complete_night(game_date):
            print(f"Cards for {game_date:%B %d} are already done (all games were final). Nothing to do.")
            return ALREADY_DONE
        if not wait_for_internet():
            print("\nProblem: no internet connection after 10 minutes. The next scheduled run will try again.")
            return 1

    print(f"Getting NBA stats for games on {game_date:%A, %B %d, %Y} (US date)...")

    try:
        if os.environ.get("HL_NBA_SOURCE", "").lower() == "live":
            # On GitHub's servers stats.nba.com is blocked: use the box scores fetch_scores.py saved
            performances, not_included = top_performances_from_boxes(game_date, args.top)
        else:
            performances, not_included = top_performances(game_date, args.top)
    except RuntimeError as problem:
        print(f"\nProblem: {problem}")
        return 1
    except Exception as problem:  # anything unexpected: say what it was so the log shows it
        print(f"\nUnexpected problem: {type(problem).__name__}: {problem}")
        return 1

    if not_included:
        print("\nThese games are NOT included yet:")
        for game in not_included:
            print(f"  - {game}")
        print("  Run this again after they finish to include them.")

    if not performances:
        print("\nNo finished games on that date, so no cards were made.")
        if not not_included:  # no games at all that night: nothing to retry
            done_marker.parent.mkdir(parents=True, exist_ok=True)
            done_marker.touch()
        return 0

    folder = OUTPUT / game_date.isoformat()
    print(f"\nTop {len(performances)} by Game Score:")
    paths = []
    for p in performances:
        path = make_card(p, game_date, folder)
        paths.append(path)
        print(f'  {p["rank"]}. {p["player"]} ({p["team"]}): '
              f'{p["pts"]} PTS, {p["reb"]} REB, {p["ast"]} AST  '
              f'[Game Score {p["game_score"]}]  -> {path.name}')

    print(f"\nDone! Cards saved in: {folder}")
    publish_to_website(performances, game_date, paths, complete=not not_included)
    if not not_included:
        done_marker.touch()  # every game was final, so later scheduled runs can skip this night
    return 0


def wait_for_internet(max_minutes=10):
    """After the PC wakes up, the internet can take a minute to come back. Wait for NBA.com."""
    deadline = time.time() + max_minutes * 60
    waited = False
    while True:
        try:
            socket.create_connection(("stats.nba.com", 443), timeout=5).close()
            if waited:
                print("Internet is back.")
            return True
        except OSError:
            if time.time() > deadline:
                return False
            if not waited:
                print("No internet yet (the PC may have just woken up). Waiting...")
                waited = True
            time.sleep(15)


def website_has_complete_night(game_date):
    """True if the website already shows this night's cards with every game final.
    (On GitHub's servers the output folder starts empty each run, so this is how it knows.)"""
    try:
        shown = json.loads(WEB_DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return shown.get("date") == game_date.isoformat() and shown.get("complete", False)


def publish_to_website(performances, game_date, paths, complete=False):
    """Copy the cards into the website and update data/performances.json (the Top Performances section)."""
    if WEB_DATA.exists():
        current = json.loads(WEB_DATA.read_text(encoding="utf-8")).get("date", "")
        if current > game_date.isoformat():
            print(f"Website not changed: it already shows a newer night ({current}).")
            return

    folder = WEB_CARDS / game_date.isoformat()
    if folder.exists():
        shutil.rmtree(folder)  # replace any earlier (incomplete) set for this night
    folder.mkdir(parents=True)

    cards = []
    for p, path in zip(performances, paths):
        shutil.copy2(path, folder / path.name)
        won = p["result"] == "W"
        where = "vs" if "vs." in p["matchup"] else "@"
        cards.append({
            "rank": p["rank"], "player": p["player"], "team": p["team"], "team_name": p["team_name"],
            "line": f'{p["pts"]} PTS · {p["reb"]} REB · {p["ast"]} AST',
            "game": f'{"W" if won else "L"} {p["team_score"]}–{p["opponent_score"]} {where} {p["opponent"]}',
            "game_score": p["game_score"],
            "image": f"assets/cards/{game_date.isoformat()}/{path.name}",
        })

    WEB_DATA.parent.mkdir(parents=True, exist_ok=True)
    WEB_DATA.write_text(json.dumps({
        "date": game_date.isoformat(),
        "date_label": f"{game_date:%B} {game_date.day}, {game_date.year}",
        "complete": complete,  # every game of the night was final
        "cards": cards,
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    # Keep the website's card folders small: only the last 7 nights.
    nights = sorted(d for d in WEB_CARDS.iterdir() if d.is_dir())
    for old in nights[:-7]:
        shutil.rmtree(old)
    print(f"Website updated: Top Performances now shows {game_date:%B %d}.")


if __name__ == "__main__":
    sys.exit(main())
