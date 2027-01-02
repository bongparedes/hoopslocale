"""
Pinoy player sections: finds the Filipino players listed in a player file in the saved box
scores, and keeps their game-by-game stat lines for the website. Three groups use it:

    imports  pinoy_imports.json -> website/data/pinoys.json   (KBL, B.Premier, B.One: Pinoy Asian Imports)
    nba      pinoy_nba.json     -> website/data/nba_pinoys.json (NBA Pinoys)
    abroad   pinoy_abroad.json  -> website/data/abroad.json   (Pinoys in Europe & Mexico)

fetch_scores.py calls update_all() after it saves new box scores. You can also run this file
on its own to rebuild the lists from the box scores already saved:

    python pinoys.py
"""

import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

import bleague

PROJECT = Path(__file__).parent
BOX_FOLDER = PROJECT / "website" / "data" / "box"
SCORES_FILE = PROJECT / "website" / "data" / "scores.json"
DATA = PROJECT / "website" / "data"
MANILA = timezone(timedelta(hours=8))

GROUPS = {
    "imports": {"players": PROJECT / "pinoy_imports.json", "output": DATA / "pinoys.json", "label": "Pinoy Asian Imports"},
    "nba": {"players": PROJECT / "pinoy_nba.json", "output": DATA / "nba_pinoys.json", "label": "NBA Pinoys"},
    "abroad": {"players": PROJECT / "pinoy_abroad.json", "output": DATA / "abroad.json", "label": "Pinoys in Europe & Mexico"},
}
# Shown names of the league keys used in leagues.json and in the player files
LEAGUES = {"kbl": "KBL", "bleague": "B.Premier", "bone": "B.One", "nba": "NBA", "acb": "ACB", "bbl": "BBL",
           "aba": "ABA League", "hrv": "Croatian League", "bcl": "Champions League",
           "fec": "FIBA Europe Cup", "lnbp": "LNBP", "ncaa": "NCAA"}
# Month a season starts in (default September). Mexico's LNBP runs about July to November.
SEASON_START_MONTH = {"lnbp": 7}
# Leagues whose card shows the official season averages and nothing else until a game is tracked.
AVERAGES_ONLY = {"bone"}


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


def competitions(player):
    """The player's main league first, then any others tracked for them ('also')."""
    return [player["league"]] + [c for c in player.get("also", []) if c != player["league"]]


def load_players(players_file):
    players = json.loads(players_file.read_text(encoding="utf-8"))["players"]
    lookup = {}  # (league, normalized name) -> list of players with that name form
    for p in players:
        for league in competitions(p):
            for form in name_forms(p):
                lookup.setdefault((league, form), []).append(p)
    return players, lookup


def _team_ok(player, team_name):
    """'team_match' words (optional) make sure 'K. Clark' is Vechta's K. Clark and not another one."""
    words = player.get("team_match")
    return not words or any(w.lower() in team_name.lower() for w in words)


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


def profile(player):
    """Position and height for the card. 'height' is typed in the player files the way the source
    writes it, 6'5" or 196 cm; the card shows both."""
    height = str(player.get("height") or "")
    feet, cm = re.fullmatch(r"(\d)'(\d+)\"", height), re.fullmatch(r"(\d{3}) cm", height)
    if feet:
        height = f"{height} ({round((int(feet[1]) * 12 + int(feet[2])) * 2.54)} cm)"
    elif cm:
        inches = round(int(cm[1]) / 2.54)
        height = f"{inches // 12}'{inches % 12}\" ({cm[1]} cm)"
    return {"position": player.get("position") or "", "height": height}


def add_plus_minus(games, players, pages):
    """Put plus/minus ('pm') on the game lines of the Asian imports. API-Sports doesn't have it, so:
    B.Premier and B.One come from the player's bleague.jp page (last five games; the box score for
    B.One), the KBL from the 'plus_minus' list typed in pinoy_imports.json."""
    typed = {p["name"]: p.get("plus_minus") or {} for p in players}
    logs = {name: {g["date"]: g for g in bleague.game_log(page)} for name, page in pages.items()}
    for g in games:
        if g["dnp"]:
            continue
        official = logs.get(g["player"], {}).get(g["date"])
        if g["league"] in ("bleague", "bone") and official and official["pts"] == g["pts"]:
            g["pm"] = official["pm"]
        elif g["league"] == "kbl" and g["date"] in typed.get(g["player"], {}):
            g["pm"] = typed[g["player"]][g["date"]]


def season_plus_minus(player, start):
    """KBL season plus/minus per game from the typed-in list, and the date it goes up to."""
    values = {d: v for d, v in (player.get("plus_minus") or {}).items() if d >= start}
    return {"pm": round(sum(values.values()) / len(values), 1), "pm_to": max(values)} if values else {}


def _line(league, box_path, box, side, player, game_date):
    team, opp = box["teams"][side], box["teams"][1 - side]
    won = box.get("final") and (team["score"] or 0) > (opp["score"] or 0)
    lost = box.get("final") and (team["score"] or 0) < (opp["score"] or 0)
    return {
        "date": game_date, "league": league, "league_name": LEAGUES.get(league, league),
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


def season_start_date(today=None, league=None):
    """Most seasons run from about October to May, so a season 'starts' on Sept 1.
    Mexico's LNBP (July to November) starts on July 1."""
    today = today or date.today()
    month = SEASON_START_MONTH.get(league, 9)
    year = today.year if today.month >= month else today.year - 1
    return f"{year}-{month:02d}-01"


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

    result = {"gp": gp, "tracked_gp": tgp, "since": min((g["date"] for g in played), default=None),
              "last_date": max((g["date"] for g in lines if not g["dnp"]), default=None)}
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
                "reb": _number(c[20]), "ast": _number(c[21]), "pm": _number(c[-1]),
                "fg_pct": _number(c[8]), "tp_pct": _number(c[14]), "ft_pct": _number(c[17]),
            }
        if len(rows) < 50 or len(found) == len(wanted):
            break
        time.sleep(1)
    return found


def official_bone(players, pages):
    """Official B.One season averages, read from each player's own bleague.jp page.
    Returns the same shape as official_bleague. A player whose page can't be read is left out."""
    today = datetime.now(MANILA).date()
    season = today.year if today.month >= 8 else today.year - 1
    label = f"{season}-{(season + 1) % 100:02d}"
    found = {}
    for p in players:
        if p.get("league") != "bone" or p["name"] not in pages:
            continue
        try:
            text = re.sub(r"(?s)<(script|style).*?</\1>", "", pages[p["name"]])
            text = re.sub(r"[\s|]*\|[\s|]*", "|", re.sub(r"<[^>]+>", "|", text))
            # The first "2026-27|BO|" row is the per-game table: season, division, club, position
            # (sometimes blank), G, GS, MIN, MIN/G, PTS, FGM, FGA, FG%, 2PM, 2PA, 2P%, 3PM, 3PA,
            # 3P%, FTM, FTA, FT%, OREB, DREB, REB, AST, TO, ST, BS, BSR, F, FD, EFF, +/-.
            # Total minutes ("406:26") is the anchor.
            row = text.split(f"|{label}|BO|", 1)
            if len(row) < 2:
                continue   # no B.One games this season yet
            c = row[1].split("|")[:32]
            i = next(n for n, cell in enumerate(c) if re.fullmatch(r"\d+:\d\d", cell))
            found[p["name"]] = {
                "as_of": today.isoformat(), "source": "B.League", "official": True,
                "gp": int(c[i - 2]), "min": _minutes(c[i + 1]), "pts": _number(c[i + 2]),
                "reb": _number(c[i + 17]), "ast": _number(c[i + 18]), "pm": _number(c[i + 26]),
                "fg_pct": _number(c[i + 5]), "tp_pct": _number(c[i + 11]), "ft_pct": _number(c[i + 14]),
            }
        except Exception as problem:
            print(f"  B.One: couldn't read {p['name']}'s season stats ({problem})")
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


def update(group="imports", quiet=False):
    """Scan the saved box scores of the group's leagues and update its website data file."""
    settings = GROUPS[group]
    OUTPUT_FILE, label = settings["output"], settings["label"]
    if not settings["players"].exists():
        return []
    players, lookup = load_players(settings["players"])
    leagues = sorted({c for p in players for c in competitions(p)})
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

    # bleague.jp: the players' own pages, and box scores of B.One games we don't have yet
    pages = bleague.player_pages(players)
    bleague.save_bone_boxes(players, pages, BOX_FOLDER, {game_id for _, game_id in found})

    new_matches = []
    for league in leagues:
        for path in BOX_FOLDER.glob(f"{league}-*.json"):
            box = json.loads(path.read_text(encoding="utf-8"))
            game_date = box.get("date") or dates.get(path.name) or _date_from_save_time(path)
            for side, team in enumerate(box["teams"]):
                team_key = f'{league}|{team["name"]}'
                listed = []
                for p in team["players"]:
                    who = next((w for w in lookup.get((league, _norm(p["name"])), [])
                                if _team_ok(w, team["name"])), None)
                    if not who:
                        continue
                    listed.append(who["name"])
                    key = (who["name"], path.name)
                    if key not in found:
                        new_matches.append(f'{who["name"]} = "{p["name"]}" ({team["name"]})')
                    line = {"player": who["name"], **_line(league, path, box, side, p, game_date)}
                    if (found.get(key) or {}).get("pm") is not None:
                        line["pm"] = found[key]["pm"]  # read on an earlier run
                    found[key] = line
                if box.get("final"):
                    team_games.setdefault(team_key, {})[path.name] = {"date": game_date, "listed": listed}
                if team.get("logo"):
                    team_logos[team_key] = team["logo"]

    # Keep every game of the current season (most seasons start in the fall, the LNBP's in July).
    starts = {lg: season_start_date(league=lg) for lg in set(leagues) | {g["league"] for g in found.values()}}
    games = sorted((g for g in found.values() if g["date"] >= starts[g["league"]]),
                   key=lambda g: (g["date"], g["player"]), reverse=True)
    for g in games:
        if g.get("box") and not (PROJECT / "website" / g["box"]).exists():
            g["box"] = None  # box score file was cleaned up; keep the stat line
        if g.get("min") and not re.search(r"\d", str(g["min"])):
            g["dnp"], g["min"] = True, ""  # the KBL feed writes "michuljeon" (did not play) as the minutes
    add_plus_minus(games, players, pages)

    # Drop team games from earlier seasons
    for key in list(team_games):
        start = starts.get(key.split("|")[0]) or season_start_date()
        team_games[key] = {g: v for g, v in team_games[key].items() if v["date"] >= start}

    # Official whole-season averages where the league publishes them (B.Premier)
    try:
        official = official_bleague(players)
    except Exception as problem:  # bleague.jp not answering: keep the tracked numbers this run
        official = {}
        print(f"  {label}: couldn't get B.League season stats ({problem})")
    official.update(official_bone(players, pages))
    last_averages = {p["name"]: p.get("averages") for p in previous.get("players", [])}

    roster = []
    for p in players:
        mine = [g for g in games if g["player"] == p["name"]]
        # Averages are for the main league; the game list shows every competition tracked.
        main = [g for g in mine if g["league"] == p["league"]]
        # The team typed in the player file wins; otherwise the team from their latest game.
        team = p.get("team") or (main[0]["team"] if main else mine[0]["team"] if mine else "")
        team_key = f'{p["league"]}|{team}'
        # Typed-in season numbers count only for the season they're from
        base = official.get(p["name"]) or p.get("season_so_far")
        if base and base.get("as_of") and base["as_of"] < starts.get(p["league"], season_start_date(league=p["league"])):
            base = None
        shown = averages(main, base)
        if shown and base and base.get("pm") is not None:
            shown["pm"] = base["pm"]
        elif shown:
            shown.update(season_plus_minus(p, starts[p["league"]]))
        if p["league"] in AVERAGES_ONLY and not base:
            # Their page didn't answer this run: keep the last numbers if they're from this season
            old = last_averages.get(p["name"])
            if old and old.get("base") and old["base"]["as_of"] >= season_start_date(league=p["league"]):
                shown = old
        roster.append({
            "name": p["name"], "league": p["league"], "league_name": LEAGUES.get(p["league"], p["league"]),
            **profile(p), "team": team, "team_logo": team_logos.get(team_key) or (mine[0]["team_logo"] if mine else None),
            "last": mine[0] if mine else None, "games": len([g for g in mine if not g["dnp"]]),
            "averages": shown,
            "averages_only": p["league"] in AVERAGES_ONLY,
            # Only for players who have played this season: a new signing who hasn't debuted
            # isn't "sat out or injured"; the card says no games tracked yet instead.
            "missed": missed_games(p["name"], team, team_games.get(team_key, {})) if mine or base else None,
        })

    OUTPUT_FILE.write_text(json.dumps({
        "updated": datetime.now(MANILA).isoformat(timespec="minutes"),
        "players": roster, "games": games,
        "team_games": team_games, "team_logos": team_logos,
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    if not quiet:
        print(f"  {label}: {len(games)} game line(s) for {sum(1 for r in roster if r['last'])} of {len(players)} players"
              f"; official season averages for {len(official)}")
        for match in new_matches:
            print(f"    new: {match}")
    return games


def update_all(quiet=False):
    """Update every group. A problem in one group doesn't stop the others."""
    problems = []
    for group in GROUPS:
        try:
            update(group, quiet)
        except Exception as problem:
            problems.append(f'{GROUPS[group]["label"]}: {problem}')
    return problems


if __name__ == "__main__":
    for problem in update_all():
        print(f"  Problem: {problem}")
    sys.exit(0)
