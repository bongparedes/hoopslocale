"""
Pinoy Imports: finds the Filipino players listed in pinoy_imports.json in KBL and B.Premier
box scores, and keeps their game-by-game stat lines in website/data/pinoys.json.

fetch_scores.py calls update() after it saves new box scores. You can also run this file on
its own to rebuild the list from the box scores already saved:

    python pinoys.py
"""

import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

PROJECT = Path(__file__).parent
PLAYERS_FILE = PROJECT / "pinoy_imports.json"
BOX_FOLDER = PROJECT / "website" / "data" / "box"
SCORES_FILE = PROJECT / "website" / "data" / "scores.json"
OUTPUT_FILE = PROJECT / "website" / "data" / "pinoys.json"
MANILA = timezone(timedelta(hours=8))

LEAGUES = {"kbl": "KBL", "bleague": "B.Premier"}


def _norm(text):
    """'A.J. Edu' / 'a j  edu' -> 'a j edu' so different spellings compare equal."""
    return " ".join(re.sub(r"[.,]", " ", text.lower()).split())


def name_forms(player):
    """Every way the stats feed might write this player's name."""
    forms = set()
    for first in [player["first"]] + player.get("other_first", []):
        for last in [player["last"]] + player.get("other_last", []):
            initial = first.strip()[0]
            for form in (f"{first} {last}", f"{last} {first}", f"{initial}. {last}", f"{last} {initial}."):
                forms.add(_norm(form))
    return forms


def load_players():
    players = json.loads(PLAYERS_FILE.read_text(encoding="utf-8"))["players"]
    lookup = {}  # (league, normalized name) -> player
    for p in players:
        for form in name_forms(p):
            lookup[(p["league"], form)] = p
    return players, lookup


def _game_dates():
    """Box score file name -> game date, from scores.json (box files don't all have dates)."""
    dates = {}
    if SCORES_FILE.exists():
        for league in json.loads(SCORES_FILE.read_text(encoding="utf-8"))["leagues"]:
            for g in league["games"]:
                if g.get("box"):
                    dates[Path(g["box"]).name] = g["date"]
    return dates


def _date_from_save_time(path):
    """Only for older box files saved before they recorded the game date.
    KBL and B.League games end by about 8 PM Manila time, so a box score saved before 4 PM
    was from the night before; one saved at 4 PM or later is from the same day."""
    saved = datetime.fromtimestamp(path.stat().st_mtime, MANILA)
    return (saved.date() - timedelta(days=1 if saved.hour < 16 else 0)).isoformat()


def _line(league, box_path, box, side, player, game_date):
    team, opp = box["teams"][side], box["teams"][1 - side]
    won = box.get("final") and (team["score"] or 0) > (opp["score"] or 0)
    lost = box.get("final") and (team["score"] or 0) < (opp["score"] or 0)
    return {
        "date": game_date, "league": league,
        "team": team["name"], "team_logo": team.get("logo"),
        "opponent": opp["name"], "where": "vs" if side == 1 else "@",
        "result": "W" if won else "L" if lost else "",
        "score": f'{team["score"]}–{opp["score"]}' if team.get("score") is not None else "",
        "final": bool(box.get("final")), "status_text": box.get("status_text", ""),
        "dnp": player.get("dnp", False), "min": player.get("min", ""),
        "pts": player.get("pts"), "reb": player.get("reb"), "ast": player.get("ast"),
        "stl": player.get("stl"), "blk": player.get("blk"),
        "fgm": player.get("fgm"), "fga": player.get("fga"),
        "tpm": player.get("tpm"), "tpa": player.get("tpa"),
        "ftm": player.get("ftm"), "fta": player.get("fta"),
        "game": box_path.name,  # permanent ID for this game
        "box": f"data/box/{box_path.name}",
        "feed_name": player["name"],
    }


def season_start_date(today=None):
    """KBL and B.League seasons run from about October to May; a season 'starts' on Sept 1."""
    today = today or date.today()
    year = today.year if today.month >= 9 else today.year - 1
    return f"{year}-09-01"


def _seconds(clock):
    try:
        minutes, seconds = str(clock).split(":")
        return int(minutes) * 60 + int(seconds)
    except ValueError:
        return 0


def averages(lines, season_so_far=None):
    """
    Per-game averages over the games a player actually played (DNPs don't count).

    If season_so_far (typed into pinoy_imports.json) has a 'gp', those numbers count as the
    season up to its 'as_of' date, and only tracked games AFTER that date are added on top.
    """
    base = season_so_far if season_so_far and season_so_far.get("gp") else None
    played = [g for g in lines if not g["dnp"] and (not base or g["date"] > base["as_of"])]
    tgp = len(played)
    bgp = int(base["gp"]) if base else 0
    gp = tgp + bgp
    if not gp:
        return None

    def total(key):
        return sum(g.get(key) or 0 for g in played)

    def tracked_pct(made, tried):
        return 100 * total(made) / total(tried) if total(tried) else None

    tracked = {
        "min": sum(_seconds(g.get("min")) for g in played) / 60, "pts": total("pts"),
        "reb": total("reb"), "ast": total("ast"),
    }

    result = {"gp": gp, "tracked_gp": tgp, "since": min((g["date"] for g in played), default=None)}
    for key in ("min", "pts", "reb", "ast"):
        b = base.get(key) if base else None
        if b is not None:
            result[key] = round((b * bgp + tracked[key]) / gp, 1)
        else:
            result[key] = round(tracked[key] / tgp, 1) if tgp else None
    for key, made, tried in (("fg_pct", "fgm", "fga"), ("tp_pct", "tpm", "tpa"), ("ft_pct", "ftm", "fta")):
        b = base.get(key) if base else None
        t = tracked_pct(made, tried)
        if b is not None and t is not None:
            # The typed-in numbers don't include attempts, so mix the two by games played.
            result[key] = round((b * bgp + t * tgp) / gp, 1)
        else:
            value = b if b is not None else t
            result[key] = round(value, 1) if value is not None else None
    if base:
        result["base"] = {"as_of": base["as_of"], "source": base.get("source") or "", "gp": bgp,
                          "official": bool(base.get("official"))}
    return result


BLEAGUE_STATS = "https://www.bleague.jp/en/stats/"


def _minutes(clock):
    """'20:17' -> 20.3 (minutes as a number)"""
    return round(_seconds(clock) / 60, 1) if clock else None


def _number(text):
    try:
        return float(str(text).rstrip("%"))
    except ValueError:
        return None


def official_bleague(players):
    """Official B.Premier season averages from bleague.jp, for players with a 'bleague_id'.
    Returns {player name: season numbers in the same shape as season_so_far}."""
    wanted = {p["bleague_id"]: p["name"] for p in players if p.get("league") == "bleague" and p.get("bleague_id")}
    if not wanted:
        return {}
    today = datetime.now(MANILA).date()
    season = today.year if today.month >= 8 else today.year - 1   # B.League's "2026" = the 2026-27 season
    found = {}
    for index in range(0, 1000, 50):   # 50 players a page, most points first
        params = dict(data_format="json", year=season, tab=1, target="player-b1", value="AveragePoints",
                      o="desc", e=2, dt="avg", index=index)
        rows = requests.get(BLEAGUE_STATS, params=params, timeout=30).json().get("topics", [])
        for row in rows:
            pid = re.search(r"PlayerID=(\d+)", row)
            if not pid or pid.group(1) not in wanted:
                continue
            # Number cells in order: rank, G, GS, MIN, MIN/G, PTS, FGM, FGA, FG%, 2PM, 2PA, 2P%,
            # 3PM, 3PA, 3P%, FTM, FTA, FT%, OREB, DREB, REB, AST, ...
            c = re.findall(r"<td[^>]*>([^<]*)</td>", row)
            found[wanted[pid.group(1)]] = {
                "as_of": today.isoformat(), "source": "B.League", "official": True,
                "gp": int(_number(c[1]) or 0), "min": _minutes(c[4]), "pts": _number(c[5]),
                "reb": _number(c[20]), "ast": _number(c[21]),
                "fg_pct": _number(c[8]), "tp_pct": _number(c[14]), "ft_pct": _number(c[17]),
            }
        if len(rows) < 50 or len(found) == len(wanted):
            break
        time.sleep(1)
    return found


def missed_games(player_name, team, games_of_team):
    """How many of the team's most recent tracked games this player wasn't listed in, in a row.
    The scores feed only lists players who got on the court, so this usually means they sat out."""
    if not team or not games_of_team:
        return None
    count, earliest, latest = 0, None, None
    for game in sorted(games_of_team.values(), key=lambda g: g["date"], reverse=True):
        if player_name in game["listed"]:
            break
        count += 1
        earliest = game["date"]
        latest = latest or game["date"]
    return {"count": count, "team": team, "from": earliest, "to": latest} if count else None


def update(quiet=False):
    """Scan saved KBL and B.Premier box scores and update website/data/pinoys.json."""
    players, lookup = load_players()
    dates = _game_dates()

    # Start from what we already have, so games stay listed after their box score files are cleaned up.
    found = {}
    if OUTPUT_FILE.exists():
        for line in json.loads(OUTPUT_FILE.read_text(encoding="utf-8")).get("games", []):
            game_id = line.get("game") or Path(line.get("box") or "").name
            if game_id:
                line["game"] = game_id
                found[(line["player"], game_id)] = line

    known_players = {p["name"] for p in players}
    found = {k: v for k, v in found.items() if v["player"] in known_players}  # drop removed players

    # Every tracked game per team, and which of our players were listed in it. Kept all season,
    # so a card can say "not in the box score of the team's last 3 games".
    previous = json.loads(OUTPUT_FILE.read_text(encoding="utf-8")) if OUTPUT_FILE.exists() else {}
    team_games = previous.get("team_games", {})   # "kbl|LG Sakers" -> {game id: {"date", "listed"}}
    team_logos = previous.get("team_logos", {})   # "kbl|LG Sakers" -> logo URL

    new_matches = []
    for league in LEAGUES:
        for path in BOX_FOLDER.glob(f"{league}-*.json"):
            box = json.loads(path.read_text(encoding="utf-8"))
            game_date = box.get("date") or dates.get(path.name) or _date_from_save_time(path)
            for side, team in enumerate(box["teams"]):
                team_key = f'{league}|{team["name"]}'
                listed = []
                for p in team["players"]:
                    who = lookup.get((league, _norm(p["name"])))
                    if not who:
                        continue
                    listed.append(who["name"])
                    key = (who["name"], path.name)
                    if key not in found:
                        new_matches.append(f'{who["name"]} = "{p["name"]}" ({team["name"]})')
                    found[key] = {"player": who["name"], **_line(league, path, box, side, p, game_date)}
                if box.get("final"):
                    team_games.setdefault(team_key, {})[path.name] = {"date": game_date, "listed": listed}
                if team.get("logo"):
                    team_logos[team_key] = team["logo"]

    # Keep every game of the current season (KBL and B.League seasons start in the fall).
    season_start = season_start_date()
    games = sorted((g for g in found.values() if g["date"] >= season_start),
                   key=lambda g: (g["date"], g["player"]), reverse=True)
    for g in games:
        if g.get("box") and not (PROJECT / "website" / g["box"]).exists():
            g["box"] = None  # box score file was cleaned up; keep the stat line

    # Drop team games from earlier seasons
    for key in list(team_games):
        team_games[key] = {g: v for g, v in team_games[key].items() if v["date"] >= season_start}

    # Official whole-season averages where the league publishes them (B.Premier)
    try:
        official = official_bleague(players)
    except Exception as problem:  # bleague.jp not answering: keep the tracked numbers this run
        official = {}
        print(f"  Pinoy Imports: couldn't get B.League season stats ({problem})")

    roster = []
    for p in players:
        mine = [g for g in games if g["player"] == p["name"]]
        # The team typed in pinoy_imports.json wins; otherwise the team from their latest game.
        team = p.get("team") or (mine[0]["team"] if mine else "")
        team_key = f'{p["league"]}|{team}'
        roster.append({
            "name": p["name"], "league": p["league"], "league_name": LEAGUES.get(p["league"], p["league"]),
            "team": team, "team_logo": team_logos.get(team_key) or (mine[0]["team_logo"] if mine else None),
            "last": mine[0] if mine else None, "games": len([g for g in mine if not g["dnp"]]),
            "averages": averages(mine, official.get(p["name"]) or p.get("season_so_far")),
            "missed": missed_games(p["name"], team, team_games.get(team_key, {})),
        })

    OUTPUT_FILE.write_text(json.dumps({
        "updated": datetime.now(MANILA).isoformat(timespec="minutes"),
        "players": roster, "games": games,
        "team_games": team_games, "team_logos": team_logos,
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    if not quiet:
        print(f"  Pinoy Imports: {len(games)} game line(s) for {sum(1 for r in roster if r['last'])} of {len(players)} players"
              f"; official season averages for {len(official)}")
        for match in new_matches:
            print(f"    new: {match}")
    return games


if __name__ == "__main__":
    update()
    sys.exit(0)
