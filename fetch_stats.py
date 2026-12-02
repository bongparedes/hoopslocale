"""
Gets one night's NBA stats from NBA.com and picks the best performances.

The main function is top_performances(game_date, how_many).
Everything else in this file is a helper it uses.
"""

import time
from datetime import date

import pandas as pd
from nba_api.stats.endpoints import leaguegamelog, scoreboardv3


# How many times to try NBA.com before giving up, and how long to wait between tries.
# NBA.com is sometimes slow, so a couple of retries makes the script much more reliable.
TRIES = 3
WAIT_SECONDS = 5
TIMEOUT_SECONDS = 30


def _ask_nba(make_request):
    """Run a request to NBA.com, retrying a few times if it fails or times out."""
    for attempt in range(1, TRIES + 1):
        try:
            return make_request()
        except Exception as error:  # network errors, timeouts, etc.
            if attempt == TRIES:
                raise RuntimeError(
                    f"Couldn't reach NBA.com after {TRIES} tries. "
                    f"Check your internet connection and try again later.\n"
                    f"(Details: {error})"
                ) from error
            print(f"  NBA.com didn't answer (try {attempt} of {TRIES}), retrying in {WAIT_SECONDS}s...")
            time.sleep(WAIT_SECONDS)


def season_for(game_date: date) -> str:
    """NBA seasons span two years and start in October, e.g. Nov 2026 -> '2026-27'."""
    start_year = game_date.year if game_date.month >= 9 else game_date.year - 1
    return f"{start_year}-{(start_year + 1) % 100:02d}"


def get_games(game_date: date) -> list[dict]:
    """Return every game scheduled on this date (US date), with its status and score."""
    board = _ask_nba(
        lambda: scoreboardv3.ScoreboardV3(
            game_date=game_date.isoformat(), timeout=TIMEOUT_SECONDS
        ).get_dict()
    )
    games = []
    for g in board["scoreboard"]["games"]:
        games.append({
            "game_id": g["gameId"],
            "is_final": g["gameStatus"] == 3,  # 1 = not started, 2 = live, 3 = final
            "status": g["gameStatusText"].strip(),
            "away": g["awayTeam"]["teamTricode"],
            "home": g["homeTeam"]["teamTricode"],
            "scores": {
                g["awayTeam"]["teamTricode"]: g["awayTeam"]["score"],
                g["homeTeam"]["teamTricode"]: g["homeTeam"]["score"],
            },
        })
    return games


def get_player_lines(game_date: date) -> pd.DataFrame:
    """Return one row per player who played on this date: points, rebounds, etc."""
    us_date = game_date.strftime("%m/%d/%Y")  # NBA.com wants dates like 11/02/2026
    tables = []
    # Regular season (includes NBA Cup group games), play-in, and playoffs are stored separately.
    for season_type in ["Regular Season", "PlayIn", "Playoffs"]:
        table = _ask_nba(
            lambda: leaguegamelog.LeagueGameLog(
                player_or_team_abbreviation="P",  # P = players (T would be teams)
                season=season_for(game_date),
                season_type_all_star=season_type,
                date_from_nullable=us_date,
                date_to_nullable=us_date,
                timeout=TIMEOUT_SECONDS,
            ).get_data_frames()[0]
        )
        if not table.empty:
            tables.append(table)
    return pd.concat(tables, ignore_index=True) if tables else pd.DataFrame()


def game_score(row) -> float:
    """
    John Hollinger's Game Score: one number for how good a single game was.
    Roughly: 10 is an average game, 20 is very good, 40+ is a monster night.

    THIS IS THE PLACE TO CHANGE what counts as an "interesting" performance.
    """
    return (
        row["PTS"]
        + 0.4 * row["FGM"]
        - 0.7 * row["FGA"]
        - 0.4 * (row["FTA"] - row["FTM"])
        + 0.7 * row["OREB"]
        + 0.3 * row["DREB"]
        + row["STL"]
        + 0.7 * row["AST"]
        + 0.7 * row["BLK"]
        - 0.4 * row["PF"]
        - row["TOV"]
    )


def top_performances_from_boxes(game_date: date, how_many: int = 3, site_data=None):
    """
    Same as top_performances(), but built from the NBA box scores that fetch_scores.py saved
    (website/data/box/nba-*.json), using NBA.com's live data. This is what runs on GitHub's
    servers, which stats.nba.com blocks. Run fetch_scores.py first so the box scores are fresh.
    """
    import json
    from pathlib import Path

    import boxscores

    data = Path(site_data or Path(__file__).parent / "website" / "data")
    try:
        scores = json.loads((data / "scores.json").read_text(encoding="utf-8"))
        nba = next(lg["games"] for lg in scores["leagues"] if lg["key"] == "nba")
    except (OSError, ValueError, KeyError, StopIteration) as error:
        raise RuntimeError(f"No NBA scores saved yet ({error}). Run fetch_scores.py first.") from error

    night = [g for g in nba if g.get("us_date") == game_date.isoformat()]
    unfinished = [f'{g["away"].get("code", "")} @ {g["home"].get("code", "")} ({g["status_text"]})'
                  for g in night if g["status"] != "final"]

    rows = []
    for g in night:
        if g["status"] != "final":
            continue
        path = data / "box" / f'nba-{g["id"]}.json'
        try:
            box = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            box = None
        players_ok = box and all("oreb" in p for t in box["teams"] for p in t["players"] if not p["dnp"])
        if not players_ok:  # older box score without the extra stats: get it again (free)
            try:
                box = boxscores.nba_box(g["id"])
            except Exception:
                unfinished.append(f'{g["away"].get("code", "")} @ {g["home"].get("code", "")} (box score not available)')
                continue
        for side, team in enumerate(box["teams"]):
            opp = box["teams"][1 - side]
            for p in team["players"]:
                if p["dnp"]:
                    continue
                minutes = p.get("min") or "0:00"
                row = {
                    "PLAYER_NAME": p["name"], "TEAM_ABBREVIATION": team["code"], "TEAM_NAME": team["name"],
                    "OPP": opp["code"], "HOME": side == 1, "TEAM_SCORE": team["score"], "OPP_SCORE": opp["score"],
                    "MIN": int(minutes.split(":")[0] or 0),
                    "PTS": p["pts"] or 0, "REB": p["reb"] or 0, "AST": p["ast"] or 0, "STL": p["stl"] or 0,
                    "BLK": p["blk"] or 0, "TOV": p["tov"] or 0, "PF": p.get("pf") or 0,
                    "OREB": p.get("oreb") or 0, "DREB": p.get("dreb") or 0,
                    "FGM": p["fgm"] or 0, "FGA": p["fga"] or 0, "FG3M": p["tpm"] or 0, "FG3A": p["tpa"] or 0,
                    "FTM": p["ftm"] or 0, "FTA": p["fta"] or 0,
                }
                row["GAME_SCORE"] = game_score(row)
                rows.append(row)

    rows.sort(key=lambda r: r["GAME_SCORE"], reverse=True)
    performances = []
    for rank, r in enumerate(rows[:how_many], start=1):
        won = r["TEAM_SCORE"] > r["OPP_SCORE"]
        performances.append({
            "rank": rank, "player": r["PLAYER_NAME"], "team": r["TEAM_ABBREVIATION"], "team_name": r["TEAM_NAME"],
            "opponent": r["OPP"],
            "matchup": f'{r["TEAM_ABBREVIATION"]} vs. {r["OPP"]}' if r["HOME"] else f'{r["TEAM_ABBREVIATION"]} @ {r["OPP"]}',
            "result": "W" if won else "L", "team_score": r["TEAM_SCORE"], "opponent_score": r["OPP_SCORE"],
            "minutes": r["MIN"], "pts": r["PTS"], "reb": r["REB"], "ast": r["AST"], "stl": r["STL"], "blk": r["BLK"],
            "tov": r["TOV"], "fgm": r["FGM"], "fga": r["FGA"], "fg3m": r["FG3M"], "fg3a": r["FG3A"],
            "ftm": r["FTM"], "fta": r["FTA"], "game_score": round(float(r["GAME_SCORE"]), 1),
        })
    return performances, unfinished


def top_performances(game_date: date, how_many: int = 3):
    """
    Returns (performances, unfinished_games).
      performances: list of dicts, best first, ready to put on a card.
      unfinished_games: list of short descriptions of games that aren't final yet.
    """
    games = get_games(game_date)
    final_games = {g["game_id"]: g for g in games if g["is_final"]}
    unfinished = [f'{g["away"]} @ {g["home"]} ({g["status"]})' for g in games if not g["is_final"]]

    if not final_games:
        return [], unfinished

    lines = get_player_lines(game_date)
    if lines.empty:
        return [], unfinished

    # Keep only players from games that are actually over.
    lines = lines[lines["GAME_ID"].isin(final_games)].copy()
    lines["GAME_SCORE"] = lines.apply(game_score, axis=1)
    best = lines.sort_values("GAME_SCORE", ascending=False).head(how_many)

    performances = []
    for rank, (_, row) in enumerate(best.iterrows(), start=1):
        game = final_games[row["GAME_ID"]]
        team = row["TEAM_ABBREVIATION"]
        opponent = game["home"] if team == game["away"] else game["away"]
        performances.append({
            "rank": rank,
            "player": row["PLAYER_NAME"],
            "team": team,
            "team_name": row["TEAM_NAME"],
            "opponent": opponent,
            "matchup": row["MATCHUP"],  # e.g. "OKC @ CLE" or "CLE vs. OKC"
            "result": row["WL"],        # "W" or "L"
            "team_score": game["scores"][team],
            "opponent_score": game["scores"][opponent],
            "minutes": int(row["MIN"]),
            "pts": int(row["PTS"]), "reb": int(row["REB"]), "ast": int(row["AST"]),
            "stl": int(row["STL"]), "blk": int(row["BLK"]), "tov": int(row["TOV"]),
            "fgm": int(row["FGM"]), "fga": int(row["FGA"]),
            "fg3m": int(row["FG3M"]), "fg3a": int(row["FG3A"]),
            "ftm": int(row["FTM"]), "fta": int(row["FTA"]),
            "game_score": round(float(row["GAME_SCORE"]), 1),
        })

    missing = set(final_games) - set(lines["GAME_ID"])
    for game_id in missing:
        g = final_games[game_id]
        unfinished.append(f'{g["away"]} @ {g["home"]} (final, but NBA.com box score not posted yet)')

    return performances, unfinished
