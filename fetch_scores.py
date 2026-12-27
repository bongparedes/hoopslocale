"""
Gets recent scores and box scores for the leagues in leagues.json and saves them for the website.

    python fetch_scores.py              -> last 3 days, today and tomorrow (Manila time)
    python fetch_scores.py --find PBA   -> search API-Sports for a league's ID number

Saves website/data/scores.json (all games) and website/data/box/*.json (one box score per game).

Where the data comes from:
  - NBA: NBA.com (through the nba_api package, same as the stat cards). Free.
  - EuroLeague: EuroLeague's own free data feed (no key needed).
  - PBA, B.League, KBL, FIBA: API-Sports (API-Basketball). Needs your key,
    saved in a file called apisports_key.txt in this folder (just the key, one line),
    or in an environment variable called APISPORTS_KEY.

API-Sports usage per run: 3 requests for the games (yesterday, today, tomorrow) plus 1 per
box score. Finished box scores are saved and never asked for twice. The free plan allows
100 requests a day and 10 a minute, so box score requests are spaced out and capped.
"""

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

import boxscores
import ncaa
import pinoys

PROJECT = Path(__file__).parent
LEAGUES_FILE = PROJECT / "leagues.json"
KEY_FILE = PROJECT / "apisports_key.txt"
DATA_FOLDER = PROJECT / "website" / "data"
OUTPUT_FILE = DATA_FOLDER / "scores.json"
BOX_FOLDER = DATA_FOLDER / "box"

MANILA = timezone(timedelta(hours=8))
APISPORTS_URL = "https://v1.basketball.api-sports.io"
EUROLEAGUE_URL = "https://api-live.euroleague.net/v2/competitions/{comp}/seasons/{season}/games"
EUROLEAGUE_STATS_URL = "https://api-live.euroleague.net/v3/competitions/{comp}/seasons/{season}/games/{code}/stats"

# Which days the Scores section covers. NBA and EuroLeague are free, so they can look further back.
DAYS_BACK = 3
DAYS_AHEAD = 1
# API-Sports' free plan only allows yesterday, today and tomorrow (each day = 1 request).
# On a paid plan you can raise this to match DAYS_BACK.
APISPORTS_DAYS_BACK = 1
# Most API-Sports box scores to ask for in one run (each = 1 request), and the pause
# between requests so we stay under 10 a minute.
APISPORTS_BOX_LIMIT = 30
APISPORTS_PAUSE_SECONDS = 6.5

TRIES = 3
WAIT_SECONDS = 5
TIMEOUT_SECONDS = 30

# API-Sports status codes -> what we show on the site
FINAL_CODES = {"FT", "AOT"}
NOT_STARTED_CODES = {"NS", "TBD"}
CANCELLED_CODES = {"POST", "CANC", "SUSP", "AWD", "ABD"}


# ---- Small helpers -------------------------------------------------------
def _get(url, **kwargs):
    """GET a URL and return JSON, retrying a few times if the site is slow."""
    for attempt in range(1, TRIES + 1):
        try:
            response = requests.get(url, timeout=TIMEOUT_SECONDS, **kwargs)
            response.raise_for_status()
            return response.json()
        except Exception as error:
            if attempt == TRIES:
                raise RuntimeError(f"Couldn't get {url} after {TRIES} tries. ({error})") from error
            print(f"  No answer (try {attempt} of {TRIES}), retrying in {WAIT_SECONDS}s...")
            time.sleep(WAIT_SECONDS)


def load_key():
    key = os.environ.get("APISPORTS_KEY", "").strip()
    if not key and KEY_FILE.exists():
        key = KEY_FILE.read_text(encoding="utf-8").strip()
    return key or None


def load_leagues():
    return [lg for lg in json.loads(LEAGUES_FILE.read_text(encoding="utf-8"))["leagues"] if lg.get("show", True)]


def ask_apisports(key, endpoint, params):
    data = _get(f"{APISPORTS_URL}/{endpoint}", headers={"x-apisports-key": key}, params=params)
    errors = data.get("errors")
    if errors:  # API-Sports reports problems (bad key, daily limit reached...) here
        raise RuntimeError(f"API-Sports said: {errors}")
    return data.get("response", [])


def clock(tip):
    return tip.strftime("%I:%M %p").lstrip("0")


def make_game(league_key, game_id, tip, status, status_text, round_name, home, away, fetch=None):
    """One game in the shape the website uses. 'fetch' is kept privately for getting its box score."""
    show_score = status in ("final", "live")
    for team in (home, away):
        if not show_score:
            team["score"] = None
    return {
        "id": str(game_id), "league": league_key,
        "date": tip.date().isoformat(), "time": clock(tip), "tip": tip.isoformat(timespec="minutes"),
        "status": status, "status_text": status_text, "round": round_name,
        "home": home, "away": away, "_fetch": fetch,
    }


# ---- NBA -----------------------------------------------------------------
def nba_games(days):
    """NBA games (from NBA.com) that tip off on the given Manila dates."""
    from nba_api.stats.endpoints import scoreboardv3

    games = []
    # NBA.com files games by US date, which is a day behind Manila, so look one extra day back.
    for us_day in [days[0] - timedelta(days=1)] + days:
        board = None
        for attempt in range(1, TRIES + 1):
            try:
                board = scoreboardv3.ScoreboardV3(game_date=us_day.isoformat(), timeout=TIMEOUT_SECONDS).get_dict()
                break
            except Exception as error:
                if attempt == TRIES:
                    raise RuntimeError(f"Couldn't reach NBA.com ({error})") from error
                time.sleep(WAIT_SECONDS)
        for g in board["scoreboard"]["games"]:
            tip = datetime.fromisoformat(g["gameTimeUTC"].replace("Z", "+00:00")).astimezone(MANILA)
            if tip.date() not in days:
                continue
            status = {1: "upcoming", 2: "live", 3: "final"}.get(g["gameStatus"], "upcoming")
            text = g["gameStatusText"].strip() if status != "upcoming" else clock(tip) + " PHT"

            def team(t):
                return {"name": f'{t["teamCity"]} {t["teamName"]}', "code": t["teamTricode"],
                        "logo": f'https://cdn.nba.com/logos/nba/{t["teamId"]}/global/L/logo.svg',
                        "score": t["score"]}

            game = make_game("nba", g["gameId"], tip, status, text, "",
                             team(g["homeTeam"]), team(g["awayTeam"]),
                             fetch=lambda gid=g["gameId"]: boxscores.nba_box(gid))
            game["us_date"] = (g.get("gameEt") or "")[:10]
            games.append(game)
    return games


def _nba_team(t):
    return {"name": f'{t["teamCity"]} {t["teamName"]}', "code": t["teamTricode"],
            "logo": f'https://cdn.nba.com/logos/nba/{t["teamId"]}/global/L/logo.svg', "score": t.get("score")}


def nba_games_live(days):
    """
    NBA games from NBA.com's LIVE data, for GitHub's servers (stats.nba.com blocks them).
    The live scoreboard only shows the current NBA day, so games from earlier runs (kept in
    scores.json) are carried over, and any that weren't final yet are refreshed from their box score.
    """
    from nba_api.live.nba.endpoints import scoreboard

    try:
        board = scoreboard.ScoreBoard(timeout=TIMEOUT_SECONDS).get_dict()["scoreboard"]["games"]
    except Exception as error:
        raise RuntimeError(f"Couldn't reach NBA.com's live scoreboard ({error})") from error

    games = {}
    for g in board:
        tip = datetime.fromisoformat(g["gameTimeUTC"].replace("Z", "+00:00")).astimezone(MANILA)
        status = {1: "upcoming", 2: "live", 3: "final"}.get(g["gameStatus"], "upcoming")
        text = g["gameStatusText"].strip() if status != "upcoming" else clock(tip) + " PHT"
        game = make_game("nba", g["gameId"], tip, status, text, "", _nba_team(g["homeTeam"]), _nba_team(g["awayTeam"]),
                         fetch=lambda gid=g["gameId"]: boxscores.nba_box(gid))
        game["us_date"] = (g.get("gameEt") or "")[:10]
        games[game["id"]] = game

    # Carry over earlier games that are no longer on the live scoreboard
    try:
        previous = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
        old = next((lg["games"] for lg in previous["leagues"] if lg["key"] == "nba"), [])
    except (OSError, ValueError, KeyError):
        old = []
    for g in old:
        if g["id"] in games:
            continue
        g = {k: v for k, v in g.items() if k != "box"}
        g["_fetch"] = lambda gid=g["id"]: boxscores.nba_box(gid)
        if g["status"] in ("live", "upcoming") and datetime.fromisoformat(g["tip"]) < datetime.now(MANILA):
            # It has tipped off since the last run: check its box score for the latest score/status
            try:
                box = boxscores.nba_box(g["id"])
                away, home = box["teams"]
                g["away"]["score"], g["home"]["score"] = away["score"], home["score"]
                g["status"] = "final" if box["final"] else "live"
                g["status_text"] = box["status_text"]
            except Exception:
                pass  # not started yet, or NBA.com didn't answer: keep what we had
        games[g["id"]] = g

    return [g for g in games.values() if g["date"] in {d.isoformat() for d in days}]


# ---- NCAA (NCAA.com, only the schools in pinoy_college.json) ---------------
def ncaa_games(days):
    """Games of our schools that fall on the given Manila dates. NCAA.com uses US dates,
    which are a day behind Manila's, so the US day before each Manila day is checked too."""
    schools = ncaa.school_keys()
    found, seen = [], set()
    us_days = sorted({d - timedelta(days=1) for d in days} | set(days))
    for us_day, div in ((d, v) for d in us_days for v in ncaa.divisions()):
        for g in ncaa.scoreboard(us_day, div):
            tip = ncaa.tip_time(g)
            if g["gameID"] in seen or not tip or tip.date() not in days or not ncaa.is_ours(g, schools):
                continue
            seen.add(g["gameID"])
            status, text = ncaa.status(g, tip)

            def fetch(g=g):
                return ncaa.box(g["gameID"], g)

            found.append(make_game("ncaa", g["gameID"], tip, status, text, "",
                                   ncaa.team_info(g, "home"), ncaa.team_info(g, "away"), fetch=fetch))
    return found


# ---- EuroLeague ----------------------------------------------------------
def euroleague_games(league, days):
    """Games from EuroLeague's own feed that fall on the given Manila dates."""
    today = days[DAYS_BACK]
    comp = league.get("competition", "E")
    season = f"{comp}{today.year if today.month >= 7 else today.year - 1}"  # seasons start in July
    now = datetime.now(MANILA)
    games = []
    for g in _get(EUROLEAGUE_URL.format(comp=comp, season=season)).get("data", []):
        tip = datetime.fromisoformat(g["utcDate"].replace("Z", "+00:00")).astimezone(MANILA)
        if tip.date() not in days:
            continue
        if g.get("played"):
            status, text = "final", "Final"
        elif tip <= now <= tip + timedelta(hours=3):
            status, text = "live", "In progress"
        else:
            status, text = "upcoming", clock(tip) + " PHT"

        def team(info):
            club = info["club"]
            return {"name": club.get("abbreviatedName") or club["name"], "code": club.get("tvCode", ""),
                    "logo": club.get("images", {}).get("crest"), "score": info.get("score")}

        def fetch(g=g, final=(status == "final")):
            stats = _get(EUROLEAGUE_STATS_URL.format(comp=comp, season=season, code=g["gameCode"]))
            return boxscores.euroleague_box(stats, g, final)

        games.append(make_game(league["key"], g["identifier"], tip, status, text, g.get("roundAlias", ""),
                               team(g["local"]), team(g["road"]), fetch=fetch))
    return games


# ---- API-Sports ----------------------------------------------------------
def league_matches(league, game_league, game_country):
    """Does an API-Sports game belong to this league in leagues.json?"""
    if league.get("ids"):
        return game_league["id"] in league["ids"]
    if league.get("country") and (game_country or {}).get("name") != league["country"]:
        return False
    name = game_league.get("name", "").lower()
    return any(word.lower() in name for word in league.get("match", []))


def apisports_status(g):
    code = g["status"]["short"]
    if code in FINAL_CODES:
        return "final", "Final" + (" (OT)" if code == "AOT" else "")
    if code in NOT_STARTED_CODES:
        return "upcoming", clock(datetime.fromtimestamp(g["timestamp"], MANILA)) + " PHT"
    if code in CANCELLED_CODES:
        return "cancelled", g["status"]["long"]
    return "live", g["status"]["long"]  # Q1-Q4, OT, BT (break), HT


# API-Sports puts qualifiers inside the main FIBA competition, so we tell them apart by date:
# the World Cup finals are played Aug-Sep of 2027, 2031... and the Asia Cup finals in Aug of 2025, 2029...
FIBA_FINALS = {281: (3, (8, 9)), 301: (1, (8,))}  # league ID: (year % 4, months of the finals)


def fiba_label(game_league, tip):
    name = game_league.get("name", "")
    finals = FIBA_FINALS.get(game_league["id"])
    if finals and not (tip.year % 4 == finals[0] and tip.month in finals[1]):
        return f"{name} Qualifiers"
    return name


def apisports_games(key, apisports_leagues, days):
    """One API-Sports request per day returns every basketball game; keep the ones we follow."""
    found = {lg["key"]: [] for lg in apisports_leagues}
    # The free plan's "tomorrow" goes by UTC, 8 hours behind Manila. Between midnight and 8 AM
    # Manila time our tomorrow is one day too far, and asking for it is refused: skip it then.
    last_allowed = datetime.now(timezone.utc).date() + timedelta(days=1)
    for day in (d for d in days if d <= last_allowed):
        for g in ask_apisports(key, "games", {"date": day.isoformat(), "timezone": "Asia/Manila"}):
            for league in apisports_leagues:
                if not league_matches(league, g["league"], g.get("country")):
                    continue
                # 'teams' (optional): only games of these clubs, e.g. the Pinoys abroad
                names = (g["teams"]["home"]["name"] + " " + g["teams"]["away"]["name"]).lower()
                if league.get("teams") and not any(t.lower() in names for t in league["teams"]):
                    continue
                status, text = apisports_status(g)
                tip = datetime.fromtimestamp(g["timestamp"], MANILA)
                round_name = fiba_label(g["league"], tip) if league["key"] == "fiba" else (g.get("stage") or "")

                def team(side):
                    t = g["teams"][side]
                    return {"name": t["name"], "logo": t.get("logo"), "score": g["scores"][side]["total"]}

                def fetch(g=g, final=(status == "final"), text=text):
                    rows = ask_apisports(key, "games/statistics/players", {"id": g["id"]})
                    return boxscores.apisports_box(rows, g, final, text)

                game = make_game(league["key"], g["id"], tip, status, text, round_name,
                                 team("home"), team("away"), fetch=fetch)
                game["_apisports"] = True
                found[league["key"]].append(game)
                break
    return found


def last_published(league_key, days):
    """This league's games from the last scores.json, so its tab isn't emptied when a source fails."""
    try:
        saved = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))["leagues"]
    except (OSError, ValueError, KeyError):
        return []
    wanted = {d.isoformat() for d in days}
    return [{**{k: v for k, v in g.items() if k != "box"}, "_fetch": None}
            for lg in saved if lg["key"] == league_key for g in lg["games"] if g["date"] in wanted]


def find_leagues(key, words):
    """Print API-Sports leagues whose name matches, so their IDs can go in leagues.json."""
    results = ask_apisports(key, "leagues", {"search": words})
    if not results:
        print(f'No API-Sports leagues found for "{words}". Try a shorter word.')
        return
    print(f'API-Sports leagues matching "{words}":\n')
    for lg in results:
        seasons = [str(s["season"]) for s in lg.get("seasons", [])][-3:]
        print(f'  ID {lg["id"]:>5}  {lg["name"]}  ({lg["country"]["name"]})  recent seasons: {", ".join(seasons)}')
    print('\nPut the ID number in "ids" for that league in leagues.json, e.g.  "ids": [123]')


# ---- Box scores ----------------------------------------------------------
def box_path(game):
    return BOX_FOLDER / f'{game["league"]}-{game["id"]}.json'


def update_box_scores(all_games, problems):
    """Get box scores for games that are live or finished. Finished ones are saved for good."""
    BOX_FOLDER.mkdir(parents=True, exist_ok=True)
    got, apisports_asked, skipped = 0, 0, 0
    for game in all_games:
        path = box_path(game)
        if game["status"] not in ("final", "live") or not game["_fetch"]:
            continue
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved.get("final"):
                continue  # already have the finished box score
        if game.get("_apisports"):
            if apisports_asked >= APISPORTS_BOX_LIMIT:
                skipped += 1
                continue
            if apisports_asked:
                time.sleep(APISPORTS_PAUSE_SECONDS)
            apisports_asked += 1
        try:
            box = game["_fetch"]()
        except Exception as problem:
            problems.append(f'Box score {game["league"]} {game["id"]}: {problem}')
            continue
        if box:
            box["league"] = game["league"]
            box["date"] = game["date"]
            box["updated"] = datetime.now(MANILA).isoformat(timespec="minutes")
            path.write_text(json.dumps(box, ensure_ascii=False), encoding="utf-8")
            got += 1
    print(f"  Box scores: {got} updated, {apisports_asked} API-Sports request(s) used"
          + (f", {skipped} waiting for the next run" if skipped else ""))


def mark_pinoys():
    """Put "pinoy": true on our players (all four player files) in every saved box score, so the
    website shows their names and stats in bold. Names are matched the same way as for the Pinoy
    sections. In FIBA games, any listed player counts when he's on the Philippine team."""
    lookup, everyone = {}, set()
    for group in pinoys.GROUPS.values():
        if group["players"].exists():
            players, found = pinoys.load_players(group["players"])
            for key, who in found.items():
                lookup.setdefault(key, []).extend(who)
            everyone.update(form for p in players for form in pinoys.name_forms(p))
    college = ncaa.load_players()
    in_college = ncaa._lookup(college)
    everyone.update(pinoys._norm(n) for p in college for n in [p["name"]] + p.get("other_names", []))

    def ours(league, team, name):
        if league == ncaa.LEAGUE_KEY:
            return (ncaa.school_key(team), ncaa.name_key(name)) in in_college
        if league == "fiba":
            return "philippines" in team.lower() and pinoys._norm(name) in everyone
        return any(pinoys._team_ok(p, team) for p in lookup.get((league, pinoys._norm(name)), []))

    marked = 0
    for path in BOX_FOLDER.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        box = json.loads(text)
        for team in box["teams"]:
            for player in team["players"]:
                player.pop("pinoy", None)  # start clean, in case someone was taken off a list
                if ours(path.name.split("-", 1)[0], team["name"], player["name"]):
                    player["pinoy"] = True
                    marked += 1
        new = json.dumps(box, ensure_ascii=False)
        if new != text:
            path.write_text(new, encoding="utf-8")
    print(f"  Box scores: {marked} line(s) of Filipino players marked in bold")


def clean_old_box_scores(keep_days=14):
    """Delete box scores of games more than two weeks old so the folder doesn't grow forever.
    Uses the game date saved inside each file (file dates aren't reliable on GitHub's servers,
    where every run starts from a fresh copy)."""
    cutoff = (datetime.now(MANILA).date() - timedelta(days=keep_days)).isoformat()
    for path in BOX_FOLDER.glob("*.json"):
        try:
            game_date = json.loads(path.read_text(encoding="utf-8")).get("date")
        except (OSError, ValueError):
            game_date = None
        if game_date is None:
            game_date = datetime.fromtimestamp(path.stat().st_mtime, MANILA).date().isoformat()
        if game_date < cutoff:
            path.unlink()


# ---- Main ----------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Get scores for the Hoopslocale website.")
    parser.add_argument("--find", metavar="NAME", help="search API-Sports for a league ID, e.g. --find KBL")
    parser.add_argument("--no-box", action="store_true", help="only scores, skip box scores")
    args = parser.parse_args()

    key = load_key()

    if args.find:
        if not key:
            print(f"No API-Sports key found. Save it in {KEY_FILE.name} first.")
            return 1
        find_leagues(key, args.find)
        return 0

    today = datetime.now(MANILA).date()
    days = [today + timedelta(days=n) for n in range(-DAYS_BACK, DAYS_AHEAD + 1)]
    leagues = load_leagues()
    print(f"Getting scores for {days[0]:%b %d} to {days[-1]:%b %d} (Manila time)...")

    results = {lg["key"]: [] for lg in leagues}
    problems = []

    for league in leagues:
        try:
            if league["source"] == "nba":
                # On GitHub's servers (HL_NBA_SOURCE=live) stats.nba.com is blocked, so use NBA.com's live data.
                live = os.environ.get("HL_NBA_SOURCE", "").lower() == "live"
                results[league["key"]] = nba_games_live(days) if live else nba_games(days)
            elif league["source"] == "euroleague":
                results[league["key"]] = euroleague_games(league, days)
            elif league["source"] == "ncaa":
                results[league["key"]] = ncaa_games(days)
        except RuntimeError as problem:
            problems.append(f'{league["name"]}: {problem}')

    apisports_leagues = [lg for lg in leagues if lg["source"] == "api-sports"]
    if apisports_leagues:
        if not key:
            problems.append(f"API-Sports leagues skipped: no key found (save it in {KEY_FILE.name}).")
        else:
            try:
                apisports_days = days[DAYS_BACK - APISPORTS_DAYS_BACK:]
                results.update(apisports_games(key, apisports_leagues, apisports_days))
            except RuntimeError as problem:
                problems.append(f"API-Sports: {problem} (keeping the last published games)")
                for lg in apisports_leagues:
                    results[lg["key"]] = last_published(lg["key"], days)

    all_games = [g for lg in leagues for g in results[lg["key"]]]
    if not args.no_box:
        update_box_scores(all_games, problems)
        clean_old_box_scores()

    def public(game):
        game = {k: v for k, v in game.items() if not k.startswith("_")}
        if box_path(game).exists():
            game["box"] = f"data/box/{box_path(game).name}"
        return game

    output = {
        "updated": datetime.now(MANILA).isoformat(timespec="minutes"),
        "days": [d.isoformat() for d in days],
        "leagues": [
            {"key": lg["key"], "name": lg["name"],
             "games": [public(g) for g in sorted(results[lg["key"]], key=lambda g: g["tip"])]}
            for lg in leagues if lg.get("tab", True)
        ],
    }
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(output, ensure_ascii=False, indent=1), encoding="utf-8")

    for lg in leagues:
        if not lg.get("tab", True):
            boxes = sum(1 for g in results[lg["key"]] if box_path(g).exists())
            print(f'  {lg["name"]:<11} {len(results[lg["key"]])} game(s), {boxes} box score(s) (not a Scores tab)')
    for lg in output["leagues"]:
        boxes = sum(1 for g in lg["games"] if g.get("box"))
        print(f'  {lg["name"]:<11} {len(lg["games"])} game(s), {boxes} box score(s)')
    # Pinoy sections (Asian Imports, NBA Pinoys, Pinoys in Europe & Mexico): players' lines from the box scores
    problems.extend(pinoys.update_all())

    # Pinoy College section: Filipino-heritage players in the NCAA (fills in the season by itself)
    try:
        ncaa.update()
    except Exception as problem:
        problems.append(f"Pinoy College: {problem}")

    # After everything above has saved its box scores: mark our players in them (shown in bold)
    try:
        mark_pinoys()
    except Exception as problem:
        problems.append(f"Marking Filipino players in box scores: {problem}")

    for problem in problems:
        print(f"  Problem: {problem}")
    print(f"Saved: {OUTPUT_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
