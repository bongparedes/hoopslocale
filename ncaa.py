"""
NCAA men's basketball (Divisions I, II and III), for two parts of the website:

  - the Scores section's NCAA tab: only games of the schools in pinoy_college.json
  - the Pinoy College section: the Filipino-heritage players in pinoy_college.json, game by game,
    saved to website/data/college.json

Data comes from NCAA.com, through the free ncaa-api mirror (https://github.com/henrygd/ncaa-api),
which needs no key. It can look back to any date, so the Pinoy College section fills in the whole
season by itself: every run checks the dates it hasn't finished yet (see BACKFILL_DATES_PER_RUN).

fetch_scores.py uses this file. You can also run it on its own to update the Pinoy College section:

    python ncaa.py
"""

import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

import boxscores
import pinoys

PROJECT = Path(__file__).parent
PLAYERS_FILE = PROJECT / "pinoy_college.json"
BOX_FOLDER = PROJECT / "website" / "data" / "box"
OUTPUT_FILE = PROJECT / "website" / "data" / "college.json"
MANILA = timezone(timedelta(hours=8))

API = "https://ncaa-api.henrygd.me"
LOGO = "https://www.ncaa.com/sites/default/files/images/logos/schools/bgl/{seo}.svg"
LEAGUE_KEY = "ncaa"
DIVISIONS = ("d1", "d2", "d3")  # a player's "division" in pinoy_college.json; d1 if left out
# The mirror is a free community service: go easy on it (about one request a second).
PAUSE_SECONDS = 1.0
# Most past dates (US dates) the Pinoy College section checks in one run. Filling a whole season
# takes a few runs; after that it's only the last day or two.
BACKFILL_DATES_PER_RUN = 30
BOX_KEEP_DAYS = 14  # same as fetch_scores.py: older box score files are deleted, stat lines stay
SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}

_last_request = 0.0


def _get(path):
    """GET from the mirror. Returns None if NCAA.com has nothing for it (e.g. a date with no games)."""
    global _last_request
    wait = PAUSE_SECONDS - (time.time() - _last_request)
    if wait > 0:
        time.sleep(wait)
    for attempt in range(1, 4):
        _last_request = time.time()
        try:
            response = requests.get(API + path, timeout=30)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()
        except Exception as error:
            if attempt == 3:
                raise RuntimeError(f"Couldn't get NCAA data {path} ({error})") from error
            time.sleep(5)


# ---- Schools and players ----------------------------------------------------
def school_key(text):
    """'Penn State' / 'Penn St.' / 'penn-st' -> 'penn-st', so the ways a school is written compare equal."""
    text = re.sub(r"[.'’&()]", "", str(text).lower())
    text = re.sub(r"\bstate\b", "st", text)
    return "-".join(re.split(r"[\s\-]+", text.strip()))


def name_key(text):
    """'Terrence Hill Jr.' -> 'terrence hill' (suffixes dropped; the feed may leave them out)."""
    words = re.sub(r"[.,']", "", str(text).lower()).split()
    return " ".join(w for w in words if w not in SUFFIXES)


def load_players():
    return json.loads(PLAYERS_FILE.read_text(encoding="utf-8"))["players"]


def school_keys(players=None):
    return {school_key(p["school"]) for p in (players or load_players()) if p.get("school")}


def division(player):
    """'d2', 'D2', '2', 'II', 'Division 2' -> 'd2'. Left out -> 'd1'."""
    text = str(player.get("division") or "1").lower().replace("division", "").replace(" ", "").lstrip("d")
    return {"1": "d1", "i": "d1", "2": "d2", "ii": "d2", "3": "d3", "iii": "d3"}.get(text, "d1")


def divisions(players=None):
    """The divisions that have at least one of our players (each costs one scoreboard request a day)."""
    found = {division(p) for p in (players or load_players())}
    return [d for d in DIVISIONS if d in found]


def is_ours(game, schools):
    """Is one of our schools playing in this scoreboard game?"""
    for side in ("home", "away"):
        names = game[side]["names"]
        if school_key(names.get("seo", "")) in schools or school_key(names.get("short", "")) in schools:
            return True
    return False


# ---- Scoreboard ---------------------------------------------------------------
def scoreboard(us_date, div="d1"):
    """All games of one division on one US date (NCAA.com's own dates)."""
    data = _get(f"/scoreboard/basketball-men/{div}/{us_date:%Y/%m/%d}/all-conf")
    return [item["game"] for item in (data or {}).get("games", [])]


def tip_time(game):
    try:
        return datetime.fromtimestamp(int(game["startTimeEpoch"]), MANILA)
    except (KeyError, TypeError, ValueError):
        return None


def status(game, tip):
    """('scheduled' | 'live' | 'final' | 'cancelled', text to show)"""
    state = (game.get("gameState") or "").lower()
    message = (game.get("finalMessage") or "").strip()
    if state == "final":
        # "FINAL" -> "Final", "FINAL (OT)" -> "Final (OT)", "FINAL (2OT)" -> "Final (2OT)"
        return "final", "Final" + message[5:] if message.upper().startswith("FINAL") else (message or "Final")
    if state == "live":
        period = (game.get("currentPeriod") or "").strip()
        clock = (game.get("contestClock") or "").strip()
        return "live", " ".join(x for x in (period, clock) if x) or "Live"
    if message.lower() in ("canceled", "cancelled", "postponed"):
        return "cancelled", message.title()
    return "scheduled", tip.strftime("%I:%M %p").lstrip("0") + " PHT" if tip else "TBA"


def team_info(game, side):
    names = game[side]["names"]
    score = game[side].get("score")
    return {"name": names.get("short") or names.get("full") or "", "logo": LOGO.format(seo=names["seo"]) if names.get("seo") else None,
            "score": int(score) if str(score or "").isdigit() else None}


# ---- Box scores -----------------------------------------------------------------
NCAA_STATS = ["min", "pts", "reb", "ast", "stl", "blk", "tov", "fg", "3pt", "ft"]


def _minutes(value):
    """NCAA.com gives minutes as a decimal (27.5 = 27:30)."""
    try:
        seconds = round(float(value) * 60)
    except (TypeError, ValueError):
        return ""
    return f"{seconds // 60}:{seconds % 60:02d}" if seconds else ""


def box(game_id, game):
    """One game's box score in the website's shape. game: the scoreboard game (for logos and status)."""
    data = _get(f"/game/{game_id}/boxscore")
    if not data or not data.get("teamBoxscore"):
        return None
    teams = {str(t["teamId"]): t for t in data.get("teams", [])}
    sides = {}
    for tb in data["teamBoxscore"]:
        info = teams.get(str(tb["teamId"]), {})
        players = []
        for p in tb.get("playerStats", []):
            minutes = _minutes(p.get("minutesPlayed"))
            players.append({
                "name": f'{p.get("firstName", "")} {p.get("lastName", "")}'.strip(),
                "num": str(p.get("number") or ""), "pos": p.get("position") or "",
                "starter": bool(p.get("starter")), "dnp": not minutes,
                "min": minutes,
                "pts": boxscores._int(p.get("points")), "reb": boxscores._int(p.get("totalRebounds")),
                "ast": boxscores._int(p.get("assists")), "stl": boxscores._int(p.get("steals")),
                "blk": boxscores._int(p.get("blockedShots")), "tov": boxscores._int(p.get("turnovers")),
                "fgm": boxscores._int(p.get("fieldGoalsMade")), "fga": boxscores._int(p.get("fieldGoalsAttempted")),
                "tpm": boxscores._int(p.get("threePointsMade")), "tpa": boxscores._int(p.get("threePointsAttempted")),
                "ftm": boxscores._int(p.get("freeThrowsMade")), "fta": boxscores._int(p.get("freeThrowsAttempted")),
            })
        seo = info.get("seoname")
        sides["home" if info.get("isHome") else "away"] = {
            "name": info.get("nameShort") or "", "code": info.get("name6Char") or "",
            "logo": LOGO.format(seo=seo) if seo else None,
            "score": boxscores._int((tb.get("teamStats") or {}).get("points")),
            "periods": [], "players": players, "totals": boxscores._totals(players),
        }
    if set(sides) != {"home", "away"}:
        return None
    final = (data.get("status") or "").upper() == "F" or (game.get("gameState") or "").lower() == "final"
    return {
        "status_text": "Final" if final else status(game, tip_time(game))[1], "final": final,
        "source": "NCAA.com", "stats": NCAA_STATS, "periods": [],
        "teams": [sides["away"], sides["home"]],
    }


# ---- Pinoy College section ----------------------------------------------------
def season_start(today=None):
    """College seasons start in early November."""
    today = today or date.today()
    year = today.year if today.month >= 9 else today.year - 1
    return date(year, 11, 1)


def _lookup(players):
    """(school, name) -> player"""
    lookup = {}
    for p in players:
        for name in [p["name"]] + p.get("other_names", []):
            lookup[(school_key(p["school"]), name_key(name))] = p
    return lookup


def _box_file(game_id):
    return BOX_FOLDER / f"{LEAGUE_KEY}-{game_id}.json"


def update(quiet=False):
    """Fill in any past dates not checked yet, then rebuild website/data/college.json."""
    players = load_players()
    schools = school_keys(players)
    lookup = _lookup(players)
    previous = json.loads(OUTPUT_FILE.read_text(encoding="utf-8")) if OUTPUT_FILE.exists() else {}
    known = {p["name"] for p in players}
    found = {(g["player"], g["game"]): g for g in previous.get("games", []) if g["player"] in known}
    team_games = previous.get("team_games", {})
    team_logos = previous.get("team_logos", {})
    checked = set(previous.get("checked_dates", []))
    # A new or changed player means their earlier games were never looked for: check every date again,
    # but only download box scores again for the schools of those players.
    def keys(p):
        return [f'{division(p)}|{school_key(p["school"])}|{name_key(n)}' for n in [p["name"]] + p.get("other_names", [])]
    player_list = sorted(k for p in players for k in keys(p))
    before = set(previous.get("player_list", []))  # the list whose whole season has been read
    new_schools = {school_key(p["school"]) for p in players if not set(keys(p)) <= before}
    # Finished games already read (older college.json files didn't keep this list: use the team games)
    seen_games = set(previous.get("seen_games") or [g for games in team_games.values() for g in games])
    if new_schools and previous.get("refilling") != player_list:
        checked = set()  # start reading the season again (it may take a few runs)

    new_matches = []

    def take(box_data, game_id, game_date, has_file):
        for side, team in enumerate(box_data["teams"]):
            school = school_key(team["name"])
            if school not in schools:
                continue
            team_key = f"{LEAGUE_KEY}|{team['name']}"
            listed = []
            for p in team["players"]:
                who = lookup.get((school, name_key(p["name"])))
                if not who:
                    continue
                listed.append(who["name"])
                game_name = f"{LEAGUE_KEY}-{game_id}.json"
                line = {"player": who["name"], **pinoys._line(LEAGUE_KEY, Path(game_name), box_data, side, p, game_date)}
                if not has_file:
                    line["box"] = None
                if (who["name"], game_name) not in found:
                    new_matches.append(f'{who["name"]} ({team["name"]}, {game_date})')
                found[(who["name"], game_name)] = line
            if box_data.get("final"):
                team_games.setdefault(team_key, {})[f"{LEAGUE_KEY}-{game_id}.json"] = {"date": game_date, "listed": listed}
            if team.get("logo"):
                team_logos[team_key] = team["logo"]

    # 1. Past dates not finished yet (the whole season on the first run)
    us_today = datetime.now(timezone(timedelta(hours=-5))).date()  # US Eastern, roughly
    keep_from = (datetime.now(MANILA).date() - timedelta(days=BOX_KEEP_DAYS)).isoformat()
    day, done_now, problems = season_start(), 0, []
    while day < us_today and done_now < BACKFILL_DATES_PER_RUN and not problems:
        if day.isoformat() in checked:
            day += timedelta(days=1)
            continue
        try:
            all_final = True
            for g in (g for div in divisions(players) for g in scoreboard(day, div)):
                if not is_ours(g, schools):
                    continue
                tip = tip_time(g)
                state, _ = status(g, tip)
                if state == "cancelled":
                    continue
                if state != "final":
                    all_final = False
                    continue
                game_id = g["gameID"]
                game_date = (tip.date() if tip else day).isoformat()
                ours = {school_key(g[side]["names"].get(k, "")) for side in ("home", "away") for k in ("seo", "short")}
                if f"{LEAGUE_KEY}-{game_id}.json" in seen_games and not (ours & new_schools):
                    continue  # already read, and no new player there
                path = _box_file(game_id)
                if path.exists():
                    box_data = json.loads(path.read_text(encoding="utf-8"))
                    if not box_data.get("final"):
                        box_data = None
                else:
                    box_data = None
                if box_data is None:
                    box_data = box(game_id, g)
                    if not box_data:
                        all_final = False  # try again next run
                        continue
                    box_data.update({"league": LEAGUE_KEY, "date": game_date,
                                     "updated": datetime.now(MANILA).isoformat(timespec="minutes")})
                    if game_date >= keep_from:  # recent: keep the file so the box score opens
                        BOX_FOLDER.mkdir(parents=True, exist_ok=True)
                        path.write_text(json.dumps(box_data, ensure_ascii=False), encoding="utf-8")
                take(box_data, game_id, game_date, path.exists())
                seen_games.add(f"{LEAGUE_KEY}-{game_id}.json")
            if all_final:
                checked.add(day.isoformat())
        except RuntimeError as problem:
            problems.append(str(problem))  # the mirror isn't answering: try the rest next run
            continue
        done_now += 1
        day += timedelta(days=1)
    season_read = day >= us_today and not problems

    # 2. Box scores saved by the Scores section (today's live and finished games)
    for path in BOX_FOLDER.glob(f"{LEAGUE_KEY}-*.json"):
        box_data = json.loads(path.read_text(encoding="utf-8"))
        take(box_data, path.stem.split("-", 1)[1], box_data.get("date") or "", True)

    start = season_start().isoformat()
    games = sorted((g for g in found.values() if g["date"] >= start),
                   key=lambda g: (g["date"], g["player"]), reverse=True)
    for g in games:
        if g.get("box") and not (PROJECT / "website" / g["box"]).exists():
            g["box"] = None  # box score file was cleaned up; keep the stat line
    for key in list(team_games):
        team_games[key] = {g: v for g, v in team_games[key].items() if v["date"] >= start}

    roster = []
    for p in players:
        mine = [g for g in games if g["player"] == p["name"]]
        team = mine[0]["team"] if mine else p["school"]
        team_key = f"{LEAGUE_KEY}|{team}"
        roster.append({
            "name": p["name"], "league": LEAGUE_KEY, "league_name": f"NCAA {division(p).upper()}",
            **pinoys.profile(p),
            "team": team, "team_logo": team_logos.get(team_key) or (mine[0]["team_logo"] if mine else None),
            "last": mine[0] if mine else None, "games": len([g for g in mine if not g["dnp"]]),
            "averages": pinoys.averages(mine),
            "missed": pinoys.missed_games(p["name"], team, team_games.get(team_key, {})),
        })

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps({
        "updated": datetime.now(MANILA).isoformat(timespec="minutes"),
        "players": roster, "games": games, "team_games": team_games, "team_logos": team_logos,
        "player_list": player_list if season_read or not new_schools else sorted(before),
        "refilling": None if season_read or not new_schools else player_list,
        "checked_dates": sorted(checked), "seen_games": sorted(seen_games),
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    if not quiet:
        print(f"  Pinoy College: {len(games)} game line(s) for {sum(1 for r in roster if r['last'])} of {len(players)} players"
              f" ({done_now} date(s) checked this run)")
        for match in new_matches[:40]:
            print(f"    new: {match}")
        if len(new_matches) > 40:
            print(f"    ...and {len(new_matches) - 40} more")
        missing = [p["name"] for p in players if not any(g["player"] == p["name"] for g in games)]
        if missing and checked:
            print(f"    no games found yet for: {', '.join(missing)}")
    for problem in problems:
        print(f"  Problem (Pinoy College): {problem}")
    return games


if __name__ == "__main__":
    update()
    sys.exit(0)
