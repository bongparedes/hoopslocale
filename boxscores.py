"""
Box scores for the website. Each league's data looks different, so the functions here
turn them all into one shape that the website knows how to show:

    {
      "status_text": "Final", "final": true, "source": "NBA.com",
      "stats": ["min", "pts", "reb", ...],          # columns this league provides
      "periods": ["1", "2", "3", "4", "OT"],
      "teams": [away_team, home_team],               # each: name, logo, score, periods, players, totals
    }

A player row: name, num, pos, starter, dnp, min, pts, reb, ast, stl, blk, tov,
fgm, fga, tpm, tpa, ftm, fta, pm (plus/minus). Missing numbers are left out.
"""

import re

# Columns per source (what each data feed actually has per player)
FULL_STATS = ["min", "pts", "reb", "ast", "stl", "blk", "tov", "fg", "3pt", "ft", "pm"]
APISPORTS_STATS = ["min", "pts", "reb", "ast", "fg", "3pt", "ft"]

SUM_KEYS = ["pts", "reb", "ast", "stl", "blk", "tov", "fgm", "fga", "tpm", "tpa", "ftm", "fta"]


def _int(value):
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _clock(total_seconds):
    if not total_seconds:
        return ""
    total_seconds = int(round(total_seconds))
    return f"{total_seconds // 60}:{total_seconds % 60:02d}"


def _period_labels(count, regulation=4):
    labels = [str(n) for n in range(1, min(count, regulation) + 1)]
    extra = count - regulation
    labels += ["OT"] if extra == 1 else [f"OT{n}" for n in range(1, extra + 1)] if extra > 1 else []
    return labels


def _totals(players):
    return {k: sum(p.get(k) or 0 for p in players) for k in SUM_KEYS}


# ---- NBA (NBA.com live data, through the nba_api package) -----------------
def nba_box(game_id):
    from nba_api.live.nba.endpoints import boxscore

    game = boxscore.BoxScore(game_id, timeout=30).get_dict()["game"]

    def team(t):
        players = []
        for p in t["players"]:
            s = p.get("statistics", {})
            played = p.get("played") == "1" or bool(s.get("minutes", "PT00M00.00S") not in ("", "PT00M00.00S"))
            m = re.match(r"PT(\d+)M([\d.]+)S", s.get("minutes", "") or "")
            players.append({
                "name": p["name"], "num": p.get("jerseyNum", ""), "pos": p.get("position", ""),
                "starter": p.get("starter") == "1", "dnp": not played,
                "min": f"{int(m.group(1))}:{int(float(m.group(2))):02d}" if m and played else "",
                "pts": s.get("points"), "reb": s.get("reboundsTotal"), "ast": s.get("assists"),
                "stl": s.get("steals"), "blk": s.get("blocks"), "tov": s.get("turnovers"),
                "fgm": s.get("fieldGoalsMade"), "fga": s.get("fieldGoalsAttempted"),
                "tpm": s.get("threePointersMade"), "tpa": s.get("threePointersAttempted"),
                "ftm": s.get("freeThrowsMade"), "fta": s.get("freeThrowsAttempted"),
                "pm": _int(s.get("plusMinusPoints")),
                # also kept for the Game Score formula (NBA cards made from box scores)
                "oreb": s.get("reboundsOffensive"), "dreb": s.get("reboundsDefensive"), "pf": s.get("foulsPersonal"),
            })
        return {
            "name": f'{t["teamCity"]} {t["teamName"]}', "code": t["teamTricode"],
            "logo": f'https://cdn.nba.com/logos/nba/{t["teamId"]}/global/L/logo.svg',
            "score": t["score"], "periods": [q["score"] for q in t["periods"]],
            "players": players, "totals": _totals(players),
        }

    away, home = team(game["awayTeam"]), team(game["homeTeam"])
    return {
        "status_text": game["gameStatusText"].strip(), "final": game["gameStatus"] == 3,
        "source": "NBA.com", "stats": FULL_STATS,
        "periods": _period_labels(len(home["periods"])), "teams": [away, home],
        "game_id": game_id, "us_date": (game.get("gameEt") or "")[:10],  # the NBA's own (US) game date
    }


# ---- EuroLeague (EuroLeague's own data feed) -------------------------------
def euroleague_box(stats, game, final):
    """stats: the feed's /games/{code}/stats answer. game: the game from the schedule feed."""

    def team(side, club_info):
        players = []
        for row in stats[side]["players"]:
            s, person = row["stats"], row["player"]["person"]
            seconds = s.get("timePlayed") or 0
            last, _, first = person["name"].partition(", ")
            players.append({
                "name": f"{first.title()} {last.title()}".strip(), "num": str(s.get("dorsal", "")),
                "pos": row["player"].get("positionName", "") or "", "starter": bool(s.get("startFive")),
                "dnp": seconds == 0,
                "min": _clock(seconds), "pts": _int(s.get("points")), "reb": _int(s.get("totalRebounds")),
                "ast": _int(s.get("assistances")), "stl": _int(s.get("steals")), "blk": _int(s.get("blocksFavour")),
                "tov": _int(s.get("turnovers")),
                "fgm": _int(s.get("fieldGoalsMadeTotal")), "fga": _int(s.get("fieldGoalsAttemptedTotal")),
                "tpm": _int(s.get("fieldGoalsMade3")), "tpa": _int(s.get("fieldGoalsAttempted3")),
                "ftm": _int(s.get("freeThrowsMade")), "fta": _int(s.get("freeThrowsAttempted")),
                "pm": _int(s.get("plusMinus")),
            })
        partials = club_info.get("partials", {}) or {}
        periods = [partials.get(f"partials{n}") for n in range(1, 5)]
        periods += list((partials.get("extraPeriods") or {}).values())
        periods = [p for p in periods if p is not None]
        club = club_info["club"]
        return {
            "name": club.get("abbreviatedName") or club["name"], "code": club.get("tvCode", ""),
            "logo": club.get("images", {}).get("crest"), "score": club_info.get("score"),
            "periods": periods, "players": players, "totals": _totals(players),
        }

    away, home = team("road", game["road"]), team("local", game["local"])
    return {
        "status_text": "Final" if final else "In progress", "final": final,
        "source": "EuroLeague", "stats": FULL_STATS,
        "periods": _period_labels(max(len(home["periods"]), len(away["periods"]))), "teams": [away, home],
    }


# ---- API-Sports (PBA, B.League, KBL, FIBA) ---------------------------------
def apisports_box(player_rows, game, final, status_text):
    """player_rows: the /games/statistics/players answer. game: the game from /games."""

    def team(side):
        info, scores = game["teams"][side], game["scores"][side]
        players = []
        for r in player_rows:
            if r["team"]["id"] != info["id"]:
                continue
            two_m, two_a = r["field_goals"]["total"] or 0, r["field_goals"]["attempts"] or 0
            three_m, three_a = r["threepoint_goals"]["total"] or 0, r["threepoint_goals"]["attempts"] or 0
            minutes = r.get("minutes") or ""
            players.append({
                "name": r["player"]["name"], "num": "", "pos": "",
                "starter": r.get("type") == "starters", "dnp": minutes in ("", "0:00", "00:00") or not any(ch.isdigit() for ch in minutes),
                "min": minutes,
                "pts": r.get("points"), "reb": (r.get("rebounds") or {}).get("total"), "ast": r.get("assists"),
                # API-Sports' "field goals" are 2-pointers only, so add the threes back in.
                "fgm": two_m + three_m, "fga": two_a + three_a, "tpm": three_m, "tpa": three_a,
                "ftm": r["freethrows_goals"]["total"], "fta": r["freethrows_goals"]["attempts"],
            })
        periods = [scores.get(f"quarter_{n}") for n in range(1, 5)]
        if scores.get("over_time") is not None:
            periods.append(scores["over_time"])
        periods = [p for p in periods if p is not None]
        return {
            "name": info["name"], "code": "", "logo": info.get("logo"), "score": scores.get("total"),
            "periods": periods, "players": players, "totals": _totals(players),
        }

    away, home = team("away"), team("home")
    if not away["players"] and not home["players"]:
        return None  # this game has no player stats in API-Sports
    return {
        "status_text": status_text, "final": final, "source": "API-Sports", "stats": APISPORTS_STATS,
        "periods": _period_labels(max(len(home["periods"]), len(away["periods"]))), "teams": [away, home],
    }
