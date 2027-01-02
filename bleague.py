"""
B.League pages (bleague.jp) for the Pinoy Asian Imports section. pinoys.py uses it for:

- plus/minus of each player's recent games (B.Premier and B.One), from the game log on the
  player's own page (the last five games)
- B.One box scores: the scores feed doesn't cover Japan's second division, so the games our
  players appeared in are read from bleague.jp and saved like every other box score, as
  website/data/box/bone-<game number>.json

No key needed. Game pages are large, so each finished game is read only once.
"""

import json
import re
import time
from datetime import datetime, timedelta, timezone

import requests

from boxscores import FULL_STATS, _period_labels, _totals

PLAYER_PAGE = "https://www.bleague.jp/en/roster_detail/"
GAME_PAGE = "https://www.bleague.jp/game_detail/"
MANILA = timezone(timedelta(hours=8))
WHOLE_GAME = 18          # the "PeriodCategory" of full-game rows (the others are per quarter)
MAX_GAMES_PER_RUN = 20   # new B.One box scores read in one run


def player_pages(players):
    """{player name: their bleague.jp page}. A page that can't be read is left out."""
    pages = {}
    for p in players:
        if not p.get("bleague_id"):
            continue
        try:
            answer = requests.get(PLAYER_PAGE, params={"PlayerID": p["bleague_id"]}, timeout=30)
            answer.raise_for_status()
            pages[p["name"]] = answer.text
        except Exception as problem:
            print(f"  B.League: couldn't read {p['name']}'s page ({problem})")
        time.sleep(0.5)
    return pages


def game_log(page):
    """The player's recent games: [{"key": game number, "date", "pts", "pm"}]."""
    games = []
    for row in re.findall(r"(?s)<tr.*?</tr>", page):
        key = re.search(r"ScheduleKey=(\d+)", row)
        c = [re.sub(r"<[^>]+>", "", cell).strip() for cell in re.findall(r"(?s)<td[^>]*>(.*?)</td>", row)]
        # date, opponent, HOME/AWAY, WIN/LOSE, starter mark, minutes, points, ..., efficiency, +/-
        if not key or len(c) < 30 or not re.fullmatch(r"\d{4}\.\d\d\.\d\d", c[0]):
            continue
        try:
            games.append({"key": key.group(1), "date": c[0].replace(".", "-"), "pts": int(c[6]), "pm": int(c[-1])})
        except ValueError:
            continue  # a game without numbers yet
    return games


def _team_name(name):
    """'THE SAITAMA BRONCOS' -> 'Saitama Broncos'"""
    return " ".join(w.capitalize() for w in re.sub(r"^THE ", "", name.strip()).split())


def game_box(key, our_players):
    """One finished B.One game in the website's box score format, or None if it isn't final yet."""
    answer = requests.get(GAME_PAGE, params={"ScheduleKey": key, "tab": 4}, timeout=60)
    answer.raise_for_status()
    data, _ = json.JSONDecoder().raw_decode(answer.text.split("_contexts_s3id.data = ", 1)[1].lstrip())
    game = data["Game"]
    if not game.get("GameEndedFlg"):
        return None
    ours = {p["bleague_id"]: p["name"] for p in our_players if p.get("bleague_id")}
    logos = {alt: src for src, alt in re.findall(r'<img[^>]*src="([^"]*/logo/[^"]*)"[^>]*alt="([^"]*)"', answer.text)}

    def team(side):
        players = []
        for r in data[f"{side}Boxscores"]:
            if r["PeriodCategory"] != WHOLE_GAME or not r.get("PlayerID"):
                continue
            minutes = r.get("PlayTime") or ""
            dnp = minutes in ("", "0:00", "00:00")
            players.append({
                "name": ours.get(str(r["PlayerID"])) or r["PlayerNameE"], "num": r.get("PlayerNo") or "", "pos": "",
                "starter": bool(r.get("StartingFlg")), "dnp": dnp, "min": minutes,
                "pts": r["Point"], "reb": r["RB_TOT"], "ast": r["AS"], "stl": r["ST"], "blk": r["BS"], "tov": r["TO"],
                "fgm": r["PT2M"] + r["PT3M"], "fga": r["PT2A"] + r["PT3A"], "tpm": r["PT3M"], "tpa": r["PT3A"],
                "ftm": r["FTM"], "fta": r["FTA"], "pm": None if dnp else r["PLUSMINUS"],
            })
        players.sort(key=lambda p: not p["starter"])  # starters first, as in the other box scores
        periods = [game.get(f"{side}TeamScore{n:02d}") for n in range(1, 10)]
        totals = _totals(players)
        # Team rebounds and turnovers aren't credited to a player: use the league's own team line
        whole = next((r for r in data[f"{side}Boxscores"]
                      if r["PeriodCategory"] == WHOLE_GAME and r.get("Category") == 3), None)
        if whole:
            totals.update(reb=whole["RB_TOT"], tov=whole["TO"])
        return {
            "name": _team_name(game[f"{side}TeamNameE"]), "code": "", "logo": logos.get(game[f"{side}TeamNameJ"]),
            "score": game[f"{side}TeamScore"], "periods": [q for q in periods if q is not None],
            "players": players, "totals": totals,
        }

    away, home = team("Away"), team("Home")
    if not away["players"] or not home["players"]:
        return None
    return {
        "status_text": "Final", "final": True, "source": "B.League", "stats": FULL_STATS,
        "periods": _period_labels(max(len(home["periods"]), len(away["periods"]))), "teams": [away, home],
        "league": "bone", "league_name": "B.One",
        "date": datetime.fromtimestamp(int(game["GameDateTime"]), MANILA).date().isoformat(),
        "updated": datetime.now(MANILA).isoformat(timespec="minutes"),
    }


def save_bone_boxes(players, pages, folder, already_read):
    """Save the box scores of our B.One players' recent games that we don't have yet."""
    bone = [p for p in players if p.get("league") == "bone"]
    keys = {g["key"] for p in bone if p["name"] in pages for g in game_log(pages[p["name"]])}
    new = [k for k in sorted(keys, reverse=True)
           if f"bone-{k}.json" not in already_read and not (folder / f"bone-{k}.json").exists()]
    for key in new[:MAX_GAMES_PER_RUN]:
        try:
            box = game_box(key, bone)
            if box:
                (folder / f"bone-{key}.json").write_text(json.dumps(box, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as problem:
            print(f"  B.One: couldn't read game {key} ({problem})")
        time.sleep(0.5)
