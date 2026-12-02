"""
Draws one 1080x1350 stat card (Instagram/Facebook portrait size) for one performance.

The main function is make_card(performance, game_date, save_folder).
Colors, fonts and sizes are all at the top of this file so they're easy to tweak.
"""

import re
import unicodedata
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PROJECT = Path(__file__).parent

# ---- Look and feel -------------------------------------------------------
WIDTH, HEIGHT = 1080, 1350
MARGIN = 60

ORANGE = (255, 83, 13)        # #FF530D, sampled from the brand logo
ORANGE_SHADE = (243, 75, 7)   # slightly darker, for the big background number
PANEL = (214, 58, 0)          # darker orange, for the shooting panel
WHITE = (255, 255, 255)
SOFT_WHITE = (255, 226, 210)  # white tinted orange, for small labels

LOGO_FILE = PROJECT / "brand" / "White.png"
LOGO_WIDTH = 340

# The first font found in each list is used. Montserrat matches the logo;
# Arial is the backup that every Windows PC has. You can also drop .ttf files
# into a "fonts" folder in this project and they'll be found first.
FONT_FOLDERS = [
    PROJECT / "fonts",
    Path.home() / "AppData/Local/Microsoft/Windows/Fonts",
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts/truetype/dejavu"),  # GitHub's Linux servers (no Windows fonts there)
]
BOLD_FONTS = ["Montserrat-Bold.ttf", "ariblk.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]
MEDIUM_FONTS = ["Montserrat-Medium.ttf", "Montserrat-Regular.ttf", "arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf"]


# ---- Small helpers -------------------------------------------------------
def _find_font(names):
    for name in names:
        for folder in FONT_FOLDERS:
            if (folder / name).exists():
                return folder / name
    raise FileNotFoundError(f"None of these fonts were found: {names}")


BOLD_PATH = _find_font(BOLD_FONTS)
MEDIUM_PATH = _find_font(MEDIUM_FONTS)
# Backup font with a full set of accented letters (Č, Ć, ū, ö, ...), used only
# when the main font is missing a letter, so names like "Dončić" are never misspelled.
ACCENT_SAFE_PATH = _find_font(["ariblk.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"])


def bold(size):
    return ImageFont.truetype(str(BOLD_PATH), size)


def medium(size):
    return ImageFont.truetype(str(MEDIUM_PATH), size)


def _missing_glyph(font):
    """What this font draws for a character it doesn't have (blank or a box)."""
    mask = font.getmask("\U0010FFFD")
    return mask.size, bytes(mask)


def has_all_letters(font, text):
    """True if the font can actually draw every character in text."""
    missing = _missing_glyph(font)
    for ch in set(text) - {" "}:
        mask = font.getmask(ch)
        if (mask.size, bytes(mask)) == missing:
            return False
    return True


def safe_font(font, text):
    """Use the given font, or the accent-safe backup if it can't draw this text."""
    if has_all_letters(font, text):
        return font
    return ImageFont.truetype(str(ACCENT_SAFE_PATH), font.size)


def spaced_width(draw, text, font, spacing):
    """Width of text drawn with extra space between letters."""
    if not text:
        return 0
    font = safe_font(font, text)
    return sum(draw.textlength(ch, font=font) for ch in text) + spacing * (len(text) - 1)


def draw_spaced(draw, center_x, baseline_y, text, font, fill, spacing=0):
    """Draw text centered on center_x, sitting on baseline_y, with letter spacing."""
    font = safe_font(font, text)
    x = center_x - spaced_width(draw, text, font, spacing) / 2
    for ch in text:
        draw.text((x, baseline_y), ch, font=font, fill=fill, anchor="ls")
        x += draw.textlength(ch, font=font) + spacing


def fit_font(draw, text, max_width, start_size, min_size=60, spacing=0):
    """Largest bold font (up to start_size) that makes text fit in max_width."""
    size = start_size
    while size > min_size and spaced_width(draw, text, bold(size), spacing) > max_width:
        size -= 4
    return bold(size)


def load_logo(width):
    """Open the logo, cut away the empty transparent border, and resize it."""
    logo = Image.open(LOGO_FILE).convert("RGBA")
    logo = logo.crop(logo.getchannel("A").getbbox())
    height = round(logo.height * width / logo.width)
    return logo.resize((width, height), Image.LANCZOS)


def slugify(name):
    """'Luka Dončić' -> 'luka-doncic' (safe for file names)."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def split_name(full_name):
    """'Shai Gilgeous-Alexander' -> ('SHAI', 'GILGEOUS-ALEXANDER')."""
    parts = full_name.upper().split(" ", 1)
    return (parts[0], parts[1]) if len(parts) == 2 else ("", parts[0])


# ---- The card ------------------------------------------------------------
def make_card(p: dict, game_date: date, save_folder: Path) -> Path:
    card = Image.new("RGB", (WIDTH, HEIGHT), ORANGE)
    draw = ImageDraw.Draw(card)
    center = WIDTH // 2
    usable = WIDTH - 2 * MARGIN

    # 1. Big faded rank number in the background, bottom right.
    draw.text((WIDTH - 30, HEIGHT - 40), str(p["rank"]), font=bold(760),
              fill=ORANGE_SHADE, anchor="rs")

    # 2. Logo at the top.
    logo = load_logo(LOGO_WIDTH)
    card.paste(logo, (center - logo.width // 2, 64), logo)

    # 3. "TOP PERFORMANCE #1" label in a white pill.
    label = f"TOP PERFORMANCE  #{p['rank']}"
    label_font = bold(30)
    pill_w = spaced_width(draw, label, label_font, 3) + 64
    pill_top = 64 + logo.height + 44
    draw.rounded_rectangle(
        (center - pill_w / 2, pill_top, center + pill_w / 2, pill_top + 58),
        radius=29, fill=WHITE,
    )
    draw_spaced(draw, center, pill_top + 41, label, label_font, ORANGE, spacing=3)

    # 4. Player name: first name smaller, last name huge (shrinks to fit).
    first, last = split_name(p["player"])
    y = pill_top + 58 + 92
    if first:
        draw_spaced(draw, center, y, first, bold(64), WHITE, spacing=6)
        y += 22
    first_baseline = y
    last_font = fit_font(draw, last, usable, start_size=168, spacing=2)
    y += round(last_font.size * 0.75)
    # Accents (Č, Ć, É...) stick up above normal capitals. If they'd touch the
    # first name, push the last name down just enough to leave a gap.
    top_of_last = draw.textbbox((0, y), last, font=safe_font(last_font, last), anchor="ls")[1]
    needed_gap = 26
    if first and top_of_last < first_baseline + needed_gap:
        y += first_baseline + needed_gap - top_of_last
    draw_spaced(draw, center, y, last, last_font, WHITE, spacing=2)

    # 5. Team and game result.
    y += 62
    draw_spaced(draw, center, y, p["team_name"].upper(), medium(32), SOFT_WHITE, spacing=5)
    where = "vs" if "vs" in p["matchup"] else "@"
    result = f'{p["result"]} {p["team_score"]}\u2013{p["opponent_score"]}  {where} {p["opponent"]}'
    y += 54
    draw_spaced(draw, center, y, result, bold(40), WHITE, spacing=2)

    # 6. Thin divider line.
    y += 42
    draw.line((MARGIN + 80, y, WIDTH - MARGIN - 80, y), fill=SOFT_WHITE, width=2)

    # 7. The three headline stats.
    number_font, label_font = bold(190), bold(34)
    number_y = y + 182
    for i, (value, name) in enumerate([(p["pts"], "PTS"), (p["reb"], "REB"), (p["ast"], "AST")]):
        x = MARGIN + usable * (2 * i + 1) / 6
        draw.text((x, number_y), str(value), font=number_font, fill=WHITE, anchor="ms")
        draw_spaced(draw, x, number_y + 52, name, label_font, SOFT_WHITE, spacing=6)

    # 8. Darker panel with the supporting stats.
    panel_top = number_y + 96
    panel_bottom = panel_top + 150
    draw.rounded_rectangle((MARGIN, panel_top, WIDTH - MARGIN, panel_bottom), radius=28, fill=PANEL)
    extras = [
        (str(p["stl"]), "STL"),
        (str(p["blk"]), "BLK"),
        (f'{p["fgm"]}/{p["fga"]}', "FG"),
        (f'{p["fg3m"]}/{p["fg3a"]}', "3PT"),
        (f'{p["ftm"]}/{p["fta"]}', "FT"),
    ]
    for i, (value, name) in enumerate(extras):
        x = MARGIN + usable * (2 * i + 1) / (2 * len(extras))
        draw.text((x, panel_top + 80), value, font=bold(52), fill=WHITE, anchor="ms")
        draw_spaced(draw, x, panel_top + 120, name, bold(24), SOFT_WHITE, spacing=4)

    # 9. Date at the bottom.
    footer = f"{game_date:%B} {game_date.day}, {game_date.year}".upper()
    draw_spaced(draw, center, HEIGHT - 58, footer, medium(28), SOFT_WHITE, spacing=6)

    # Save as e.g. output/2026-11-02/1_luka-doncic.png
    save_folder.mkdir(parents=True, exist_ok=True)
    path = save_folder / f'{p["rank"]}_{slugify(p["player"])}.png'
    card.save(path, optimize=True)
    return path
