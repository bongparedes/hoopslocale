# Hoopslocale Stat Cards

Makes ready-to-post 1080×1350 cards for the best NBA performances from last night.

## Everyday use

Double-click **`run_cards.bat`**. It will:

1. Get last night's NBA games from NBA.com (yesterday's date on your PC)
2. Pick the top 3 individual performances by **Game Score**
3. Save one card per player in `output\<date>\`, e.g. `output\2026-11-02\1_luka-doncic.png`
4. Open the `output` folder for you

**Timing (Philippines):** the last US games usually finish around 1–2 PM Manila time.
If you run it earlier, unfinished games are listed as "not included". Just run it again later
and the cards are replaced with the updated top 3.

## The live site: https://hoopslocale.com

| Part | Where it runs |
|---|---|
| The website | **Netlify** (project "hoopslocale"), built from the `main` branch of github.com/bongparedes/hoopslocale |
| Scores, box scores, Pinoy Imports, NBA cards | **GitHub Actions** job "Update scores and cards" (`.github/workflows/update-data.yml`) at **2, 4, 8 and 11 PM** Manila time |
| Where that data is published | The `gh-pages` branch → https://bongparedes.github.io/hoopslocale/ (the site reads it; see `website/config.js`) |
| Columns and Watch & Listen | Written at https://hoopslocale.com/admin/ (sign in with GitHub) |
| Domain | Porkbun: A record `@` → `75.2.60.5`, CNAME `www` → `hoopslocale.netlify.app` |

- **Run the data job now:** GitHub → Actions → "Update scores and cards" → Run workflow.
- **Netlify credits:** every change to `main` (a published post, or a code change) rebuilds the
  site and uses 15 of the 300 free monthly credits. The data job never touches Netlify.
  Saving a post as a **draft** (and uploading new photos) skips the rebuild and costs nothing,
  and so do changes to the data scripts and their lists (`fetch_scores.py`, `ncaa.py`,
  `pinoy_college.json`, `leagues.json` and the like), which only GitHub uses; see `netlify-ignore.sh`.
- On GitHub, stats.nba.com is blocked, so the job uses NBA.com's live data (`HL_NBA_SOURCE=live`):
  NBA cards are worked out from the saved box scores. On this PC the usual stats source is used.
- The API-Sports key is a GitHub secret called `APISPORTS_KEY` (Settings → Secrets → Actions).

## The old PC daily task (switched off since Dec 2, 2026)

GitHub now does this job, so the Windows task below is **disabled**. It can be switched back on
in Task Scheduler if ever needed (for example, while GitHub has an outage).

A Windows Task Scheduler task called **"Hoopslocale Stat Cards"** runs every day at
**2:00 PM, 4:00 PM and 8:00 PM**. Each run makes last night's cards (and puts them on the
website), then updates the website's scores. It runs in a hidden window (`run_hidden.vbs`
starts `run_scheduled.bat`), so there's no black window to close by accident.

- The 4 PM and 8 PM runs are back-ups. Once every game of a night was final, that night is
  marked done (`output\<date>\.complete`) and later runs skip the cards in a few seconds.
  If some games were still going, the next run makes the cards again with them included.
- The `output` folder pops open only when new cards were made.
- If the PC is off or asleep at run time, it runs as soon as you're back on, and waits up to
  10 minutes for the internet to reconnect.
- It only runs while you're signed in to Windows.
- Everything it prints goes to `logs\run_log.txt` line by line, and each run ends with a
  `---- finished ... ----` line. If a run has no "finished" line, it was cut off (PC shut down,
  went to sleep, or took over 30 minutes) and the last line shows how far it got.
- **To change the time, pause, or delete it:** open the Start menu, type *Task Scheduler*,
  click *Task Scheduler Library*, and find "Hoopslocale Stat Cards". Right-click for
  *Disable* / *Delete*, or double-click → *Triggers* to change the time.

## Other options

Open a terminal in this folder and run:

```
.venv\Scripts\python.exe make_cards.py --date 2026-11-02   # a specific night (US date)
.venv\Scripts\python.exe make_cards.py --top 5             # 5 cards instead of 3
```

## Website scores and box scores (NBA, EuroLeague, PBA, B.Premier, KBL, FIBA)

`fetch_scores.py` saves the last 3 days + tomorrow of games to `website\data\scores.json`, and one
box score per live or finished game to `website\data\box\`. Clicking a game on the site opens its
box score. It runs automatically after the 2 PM cards, or double-click **`run_scores.bat`** any time.

- **NBA** comes from NBA.com and **EuroLeague** from EuroLeague's own feed. Both free, no key.
- **PBA, B.Premier, KBL, FIBA** come from API-Sports (API-Basketball). Your key goes, alone on one
  line, in **`apisports_key.txt`** in this folder. Never put it in `website\`.
- API-Sports use per run: 3 requests for the games + 1 per new box score (finished box scores are
  saved and never asked for twice; at most 30 per run). Free plan: 100 a day, 10 a minute, and
  only yesterday/today/tomorrow. A run with many box scores takes a few minutes because of this.
- API-Sports box scores have minutes, points, rebounds, assists and shooting only (no steals,
  blocks or turnovers per player).
- UAAP and B.League One aren't available from API-Sports (UAAP hidden in `leagues.json`).
- To pin a league exactly, find its ID with `run_scores.bat --find KBL` and put it in
  `"ids"` in **`leagues.json`**. Set `"show": false` there to hide a league.

## NCAA and Pinoy College (Filipino-heritage players in US college basketball)

**`pinoy_college.json`** lists the Filipino-heritage NCAA players (Divisions I, II and III) and their schools.
It drives two things:

- The Scores section's **NCAA** tab shows only games of those schools, with box scores.
- The **Pinoy College** section shows each player's whole-season averages, latest game and last
  few games (saved to `website/data/college.json`).

Data comes from **NCAA.com**, through the free ncaa-api mirror (https://ncaa-api.henrygd.me,
no key, no daily limit worth worrying about). It's an unofficial, community-run mirror, so if
NCAA games stop updating, that's the first thing to check. All of this is in `ncaa.py`.

- **Add a player:** copy a line in `pinoy_college.json` and change the name and school (and
  `"division": "d2"` or `"d3"` for Division II or III; leave it out for Division I). Write the
  school as NCAA.com does ("Penn St.", "UNC Asheville", "Richmond"; "Penn State" works too).
  The name must match NCAA.com's box score; "Jr." or "II" can be left in or out. If NCAA.com
  spells someone differently, add `"other_names": ["..."]`.
- **Whole season, automatically:** NCAA.com can look back to any date, so every run checks the
  season's dates it hasn't finished yet. Adding or renaming a player makes it check the whole
  season again (spread over a run or two), so a new player's earlier games are filled in too.
  Only the new player's school's box scores are downloaded again.
- Junior colleges (JUCO, e.g. Riverside City College) aren't on NCAA.com, so they can't be added.
- NCAA.com only lists players who got on the court. A player who hasn't played (injured,
  redshirting, or listed at the wrong school) shows "Not in the box score of ..." on his card.
- Box score files are kept two weeks like every league's; older games keep their stat line.
- API-Sports isn't used for NCAA: it has NCAA scores but no player stats (checked Dec 2026).

## NBA Pinoys and Pinoys in Europe & Mexico

Two more player sections work the same way as Pinoy Asian Imports below (same code, `pinoys.py`):

- **NBA Pinoys:** players in **`pinoy_nba.json`** (Jordan Clarkson, Jalen Green, Dylan Harper,
  Ron Harper Jr., Jared McCain). Their lines come from the NBA box scores the job already saves.
  `team` must be written like NBA.com does ("New York Knicks").
- **Pinoys in Europe & Mexico:** players in **`pinoy_abroad.json`** (Boogie Ellis: ACB; Kamaka Hepa:
  ABA League; Kihei Clark: BBL; Mikh McKinney: Mexico's LNBP). `league` is the main league (its
  averages show on the card); `also` lists other competitions also tracked (Champions League,
  FIBA Europe Cup, Croatian League); those games show with the competition's name.
  The games come from API-Sports. The leagues are in `leagues.json` with `"tab": false` (followed
  but not shown as Scores tabs) and `teams` (only those clubs' games). **A player on a new club
  needs that club's name added to the league's `teams` in `leagues.json`**, or ask Claude.
- **Season averages:** typed in as `season_so_far` on Dec 21, 2026, from NBA.com and the official
  ACB, BBL, ABA League and LNBP sites; every game tracked after `as_of` is added on top. Numbers
  from an earlier season are ignored automatically once a new season starts (Sept 1; July 1 for
  the LNBP, whose season runs July to November).
- On the page the four Pinoy sections sit under one **Pinoys** drop-down in the top menu.

## Pinoy Asian Imports (Filipino imports in the KBL, B.Premier and B.One)

Every score run also checks the KBL and B.Premier box scores for the players listed in
**`pinoy_imports.json`** and saves their game-by-game lines to `website\data\pinoys.json`
(kept for the whole season). The website's Pinoy Asian Imports section shows each player's per-game
averages, latest game and last few games, and opens the full box score on a tap.

- **Averages cover the whole season:**
  - **B.Premier:** every run reads each player's official season averages from bleague.jp
    (B.League's own stats page, free, no key), using the `bleague_id` in `pinoy_imports.json`
    (the PlayerID in their bleague.jp/roster_detail/?PlayerID=... page). The card says
    "Official B.League stats". If bleague.jp doesn't answer, that run uses the tracked games.
  - **B.One** (Japan's second division, `"league": "bone"`): read every run from each player's own
    bleague.jp page. If a page doesn't answer, the card keeps the last numbers. The scores feed has
    no B.One box scores, so `bleague.py` reads the games our players were in from bleague.jp and
    saves them as `website\data\box\bone-<game number>.json`, like every other box score.
  - **KBL:** kbl.or.kr's stats can't be read automatically (its data service needs the site's
    own sign-in), so each KBL player has `season_so_far` in `pinoy_imports.json`: official
    numbers typed in from kbl.or.kr (Records → Player records, filter player type = Asian
    quota) up to the `as_of` date. Every game tracked after that date is added on top
    automatically, so these never need updating as long as the daily job runs. Filled in for
    all nine KBL players as of Dec 20, 2026. To refresh them (e.g. after the job missed some
    games), ask Claude to "refresh the KBL season numbers".
  - Without either, averages come from the games Hoopslocale has tracked, counted only when
    the player played, and the card says how many games and since when.
- **`season_so_far` fields:** `as_of` (the date the numbers go up to), `gp` (games played),
  per-game `min`, `pts`, `reb`, `ast`, and `fg_pct`, `tp_pct`, `ft_pct`. `gp: null` switches it off.
- **Plus/minus (+/-):** season average, latest game and recent games.
  - **B.Premier and B.One:** automatic, from bleague.jp (`bleague.py`).
  - **KBL:** `plus_minus` in `pinoy_imports.json` lists every game's number by date, typed in from
    the by-game tab of the player's page on kbl.or.kr (up to Jan 2, 2027). New KBL games show no
    +/- until it is refreshed, and the card then says which date the average goes up to. Ask Claude
    to "refresh the KBL season numbers".
- **Position and height:** `position` and `height` (`6'5"` or `196 cm`; the card shows both) in all
  four player files, typed in from the league, school or club rosters. Add them with each new player.
- **Team:** `team` in `pinoy_imports.json` (as the feed writes it, e.g. "LG Sakers", "Seoul Knights",
  "Mobis Phoebus") shows the team on the card before the player has a tracked game. The scores feed
  only lists players who got on the court, so when a player isn't in his team's latest box scores,
  the card says so ("Not in the box score of LG Sakers' last 3 games we tracked").

- **Add or remove a player:** edit `pinoy_imports.json` (copy a line, change the name, league,
  first and last name). Names are recognised however the feed writes them: "Kai Sotto",
  "Sotto Kai" or "K. Sotto". Put nicknames or full first names in `other_first`
  (e.g. SJ Belangel is "Samjosef", Ray Parks is "Bobby Ray").
- After editing, double-click `run_scores.bat` (or run `pinoys.py`) to update the section.
- Games are only caught while the daily GitHub job runs: the free API-Sports plan can't look
  back more than a day, so if the job misses two days or more, those games are missed. (B.Premier
  averages stay right anyway; KBL ones would need their `season_so_far` refreshed.)

## Columns and Watch & Listen (written in the online editor)

- Write at **/admin** on the website (the Sveltia CMS editor). For testing on this PC, open
  http://localhost:8765/admin/ in Chrome or Edge, choose *Work with Local Repository* and pick this folder.
  Then double-click **`run_pages.bat`** to turn your entries into pages.
- **Columns** are saved in `website\columns\posts\`. Each cover photo has fields for its credit,
  licence and source link, shown under the photo. A YouTube, TikTok, Spotify or Apple Podcasts
  link on a line by itself inside a column becomes a player.
- **Pinoy Hoopers Abroad** (weekly, every Tuesday) has its own form in the editor, with no title to
  type: each issue is titled with its publish date. Saved in `website\series\pinoy-hoopers-abroad\`
  and listed with the columns; the homepage shows only the latest issue.
- **Watch & Listen** entries (TikToks, YouTube videos/Shorts/playlists, Spotify or Apple Podcasts
  episodes and shows, or an uploaded MP3/MP4) are saved in `website\media\posts\`. They appear on
  the `/media/` page (with Videos / Shorts & TikToks / Podcasts filters) and the newest 4 on the
  homepage (untick *Show on the homepage* to leave one off). If a link can't be played,
  `run_pages.bat` says which entry and skips it.
- Keep uploaded audio/video small (under 50 MB). For full podcast episodes, upload them to
  Spotify, Apple Podcasts or YouTube and paste the link: big files slow the site down and use up
  Netlify's free bandwidth.
- Before going live: put your GitHub username and repository in `website\admin\config.yml` (`repo:`).
  On Netlify, `netlify.toml` builds these pages automatically on every publish.

## Sharing a preview link

Double-click **`run_preview.bat`**. It uploads a draft copy of the `website` folder to Netlify
(site `hoopslocale-preview-...`) and prints a link anyone can open. The link is also saved in
`logs\preview_link.txt`. Drafts don't use Netlify's monthly credits.

- Needs your Netlify personal access token in **`netlify_token.txt`** in this folder (one line).
  Make or delete tokens at app.netlify.com/user/applications#personal-access-tokens.
- It's a snapshot: run it again for a fresh link with the latest scores and cards.
- The online editor at /admin doesn't work on preview links (it needs the GitHub setup).

## What each file does

| File | What it does |
|---|---|
| `make_cards.py` | The "start here" script; ties everything together |
| `fetch_stats.py` | Gets stats from NBA.com and ranks them. **`game_score()` is where to change what counts as "interesting".** |
| `card.py` | Draws the card. Colors, fonts and sizes are at the top. |
| `run_cards.bat` | Double-click launcher for running it yourself |
| `run_scheduled.bat` | Launcher the 2 PM daily task uses (writes to `logs\run_log.txt`) |
| `fetch_scores.py` / `boxscores.py` | Scores and box scores for the website |
| `build_pages.py` / `embeds.py` | Turn your columns and videos/podcasts into website pages and players |
| `leagues.json` | Which leagues show on the site and where their scores come from |
| `run_scores.bat` / `run_pages.bat` | Double-click to update scores / columns and Watch & Listen pages |
| `website\` | The website itself (what goes on Netlify) |
| `netlify.toml` | Netlify settings |
| `pinoys.py` / `pinoy_imports.json` | Pinoy Imports section: the player list and their stat lines |
| `deploy_preview.py` / `run_preview.bat` | Upload a draft preview to Netlify and print the link |
| `.gitignore` | Keeps your keys, tokens and this PC's files off GitHub |
| `brand\` | Your logos. The cards use `White.png`. |
| `.venv\` | This project's private copy of Python and its add-ons. Don't edit. |

## About Game Score

A standard formula by John Hollinger that turns a box score into one number:
points and efficient shooting, rebounds, assists, steals and blocks count up; missed shots,
turnovers and fouls count down. About 10 is an average game; 40+ is a monster night.

## Rebuilding the setup (only if `.venv` gets deleted)

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```
