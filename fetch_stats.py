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
