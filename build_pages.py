"""
Turns what you write in the online editor (/admin) into website pages.

    python build_pages.py

Columns
  Reads   website/columns/posts/*.md
          website/series/<series>/*.md        (dated series, e.g. Pinoy Hoopers Abroad)
  Makes   website/columns/<name>/index.html   (one page per column)
          website/columns/index.html          (list of all columns)
          website/data/columns.json           (latest columns, for the homepage)
  A YouTube/TikTok/Spotify/Apple Podcasts link alone on a line in a column becomes a player.

Watch & Listen (videos, Shorts, TikToks, podcasts)
  Reads   website/media/posts/*.md
  Makes   website/media/index.html            (all of them, with Videos / Shorts / Podcasts filters)
          website/data/media.json             (latest ones, for the homepage)

Netlify runs this automatically every time you publish (see netlify.toml).
On this PC, double-click run_pages.bat after changing something.
"""

import html
import json
import os
import re
import shutil
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from urllib.parse import quote

import markdown
import yaml

from embeds import GROUPS, LABELS, _inline_markdown as auto_caption, auto_embed_markdown, embed_for, player_html

PROJECT = Path(__file__).parent
SITE = PROJECT / "website"
POSTS = SITE / "columns" / "posts"
OUT = SITE / "columns"
# Dated series: issues share one name, and the title is made from it plus the publish date,
# e.g. "Pinoy Hoopers Abroad: December 29, 2026". Folder in website/series -> name.
SERIES = {"pinoy-hoopers-abroad": "Pinoy Hoopers Abroad"}
SERIES_DIR = SITE / "series"
MANILA = timezone(timedelta(hours=8))
DATA = SITE / "data" / "columns.json"
MEDIA_POSTS = SITE / "media" / "posts"
MEDIA_OUT = SITE / "media"
MEDIA_DATA = SITE / "data" / "media.json"
SITE_URL = "https://hoopslocale.com"
HOMEPAGE_COUNT = 3
HOMEPAGE_MEDIA_COUNT = 4
# Set HL_PREVIEW_DRAFTS=1 to include drafts (marked "DRAFT PREVIEW") when checking on this PC.
# Never set on Netlify, so drafts never go live.
PREVIEW_DRAFTS = os.environ.get("HL_PREVIEW_DRAFTS") == "1"


def parse_date(text):
    """The editor saves dates the way its form shows them ("December 29, 2026 9:00 AM"); older posts use ISO."""
    for style in ("%B %d, %Y %I:%M %p", "%B %d, %Y"):
        try:
            return datetime.strptime(text.strip(), style)
        except ValueError:
            pass
    return datetime.fromisoformat(text.strip().replace("Z", "+00:00"))


def read_post(path):
    """Split a post file into its settings (front matter) and its text."""
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if not match:
        raise ValueError(f"{path.name} is missing its settings block (the part between --- lines)")
    meta = yaml.safe_load(match.group(1)) or {}
    meta["body"] = match.group(2)
    meta["slug"] = path.stem
    when = meta.get("date")
    if isinstance(when, str):
        when = parse_date(when)
    elif isinstance(when, date) and not isinstance(when, datetime):
        when = datetime(when.year, when.month, when.day)
    meta["date"] = when or datetime.fromtimestamp(path.stat().st_mtime)
    return meta


def nice_date(when):
    return f"{when:%B} {when.day}, {when.year}"


def read_series_post(path, name):
    """An issue of a dated series: same as a column, but titled with the series name and its date."""
    post = read_post(path)
    if post["date"].tzinfo:
        post["date"] = post["date"].astimezone(MANILA)
    post["series"] = name
    post["title"] = f"{name}: {nice_date(post['date'])}"
    return post


def homepage_picks(posts):
    """The newest columns, with only the latest issue of each series so longer columns stay visible."""
    picks, seen = [], set()
    for post in posts:
        if post.get("series"):
            if post["series"] in seen:
                continue
            seen.add(post["series"])
        picks.append(post)
    return picks[:HOMEPAGE_COUNT]


def credit_line(cover):
    """'Photo by X · CC BY (credit required) · Source' with a link, or '' if no credit."""
    parts = []
    if cover.get("credit"):
        parts.append(html.escape(cover["credit"]))
    license_name = cover.get("license") or ""
    if license_name and license_name not in ("My own photo", "Other"):
        parts.append(html.escape(license_name.replace(" (credit required)", "")))
    if cover.get("source_url"):
        parts.append(f'<a href="{html.escape(cover["source_url"])}" target="_blank" rel="noopener">Source</a>')
    return " · ".join(parts)


def page(title, description, body, url, image=None, share_title=None, kind="website", image_size=None, robots=None):
    """The shared page layout (same header and footer as the homepage)."""
    t, d = html.escape(title), html.escape(description or "Where we talk all things basketball.")
    st = html.escape(share_title or title)
    og_image = image if (image or "").startswith("http") else SITE_URL + (image or "/assets/round-orange.png")
    size = (f'\n  <meta property="og:image:width" content="{image_size[0]}">'
            f'\n  <meta property="og:image:height" content="{image_size[1]}">') if image_size else ""
    no_index = f'\n  <meta name="robots" content="{robots}">' if robots else ""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{t}</title>
  <meta name="description" content="{d}">
  <meta name="theme-color" content="#FF530D">
  <link rel="icon" type="image/png" href="/assets/round-orange.png">
  <link rel="canonical" href="{SITE_URL}{url}">{no_index}
  <meta property="og:type" content="{kind}">
  <meta property="og:site_name" content="Hoopslocale">
  <meta property="og:title" content="{st}">
  <meta property="og:description" content="{d}">
  <meta property="og:image" content="{html.escape(og_image)}">{size}
  <meta property="og:url" content="{SITE_URL}{url}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{st}">
  <meta name="twitter:description" content="{d}">
  <meta name="twitter:image" content="{html.escape(og_image)}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@500;600;700;800;900&family=Zilla+Slab:wght@400;500&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="/styles.css">
  <script src="/embeds.js" defer></script>
  <script src="/share.js" defer></script>
</head>
<body class="subpage">
  <header class="nav">
    <div class="wrap nav-inner">
      <a href="/" class="nav-logo" aria-label="Hoopslocale home"><img src="/assets/logo-white.png" alt="Hoopslocale"></a>
      <button class="nav-toggle" aria-label="Open menu" aria-expanded="false"><span></span><span></span></button>
      <nav class="nav-links" aria-label="Main">
        <a href="/#scores">Scores</a>
        <div class="nav-group">
          <a href="/#nba-pinoys" class="nav-group-label" aria-haspopup="true">Pinoys</a>
          <div class="nav-sub">
            <a href="/#nba-pinoys">NBA Pinoys</a>
            <a href="/#abroad">Pinoys in Europe &amp; Mexico</a>
            <a href="/#pinoys">Pinoy Asian Imports</a>
            <a href="/#college">Pinoy's in US NCAA</a>
          </div>
        </div>
        <a href="/columns/">Columns</a>
        <a href="/media/">Watch &amp; Listen</a>
        <a href="/#performances">Top Performances</a>
        <a href="/#follow" class="nav-cta">Follow</a>
      </nav>
    </div>
  </header>
  <main>
{body}
  </main>
  <footer class="footer">
    <div class="wrap footer-inner">
      <img src="/assets/logo-orange.png" alt="Hoopslocale" class="footer-logo">
      <p>&copy; {date.today().year} Hoopslocale. Photos belong to their credited owners.</p>
    </div>
  </footer>
  <script>
    const toggle = document.querySelector('.nav-toggle'), nav = document.querySelector('.nav');
    toggle.addEventListener('click', () => toggle.setAttribute('aria-expanded', nav.classList.toggle('open')));
  </script>
</body>
</html>
"""


def share_bar(url, title, where):
    """Share buttons for a column: plain links (no Facebook/X scripts, no tracking).
    /share.js adds the phone's own Share menu, Copy link, and hides Viber on computers."""
    full = SITE_URL + url
    u, t = quote(full, safe=""), quote(title, safe="")
    label = "Share this column" if where == "bottom" else "Share"
    return f"""
          <div class="share-bar share-{where}" data-url="{html.escape(full)}" data-title="{html.escape(title)}">
            <span class="share-label">{label}</span>
            <button type="button" class="share-btn share-native" hidden>Share</button>
            <a class="share-btn" href="https://www.facebook.com/sharer/sharer.php?u={u}" target="_blank" rel="noopener">Facebook</a>
            <a class="share-btn" href="https://x.com/intent/tweet?text={t}&amp;url={u}" target="_blank" rel="noopener">X</a>
            <a class="share-btn share-viber" href="viber://forward?text={quote(title + ' ' + full, safe='')}">Viber</a>
            <button type="button" class="share-btn share-copy">Copy link</button>
          </div>"""


def column_page(post):
    cover = post.get("cover") or {}
    url = f"/columns/{post['slug']}/"
    tags = "".join(f'<span class="tag">{html.escape(str(t))}</span>' for t in post.get("tags") or [])
    figure = ""
    if cover.get("image"):
        # A full caption (with links) wins over the short credit line built from the credit fields
        credit = auto_caption(cover["caption"]) if cover.get("caption") else credit_line(cover)
        figure = f"""
      <figure class="post-cover">
        <img src="{html.escape(cover['image'])}" alt="{html.escape(cover.get('alt') or '')}">
        {f'<figcaption>{credit}</figcaption>' if credit else ''}
      </figure>"""
    text = markdown.markdown(auto_embed_markdown(post["body"]), extensions=["extra", "sane_lists", "smarty"])
    body = f"""
    <article class="post">
      <header class="post-head">
        <div class="wrap post-narrow">
          {'<p class="draft-banner">DRAFT PREVIEW: not published</p>' if post.get("draft") else ''}
          <a href="/columns/" class="post-back">&larr; All columns</a>
          <h1>{html.escape(post['title'])}</h1>
          <p class="post-byline">By {html.escape(post.get('author') or 'Hoopslocale')} · <time datetime="{post['date'].isoformat()}">{nice_date(post['date'])}</time></p>
          {f'<div class="tags">{tags}</div>' if tags else ''}
          {share_bar(url, post['title'], 'top')}
        </div>
      </header>
      <div class="wrap post-narrow">{figure}
        <div class="post-body">
{text}
        </div>
        {share_bar(url, post['title'], 'bottom')}
      </div>
    </article>"""
    share = post.get("share_image") or {}
    size = (share.get("width"), share.get("height")) if share.get("width") else None
    return page(f"{post['title']} | Hoopslocale", post.get("summary"), body,
                url, share.get("image") or cover.get("image"),
                share_title=post["title"], kind="article", image_size=size,
                robots="noindex" if post.get("draft") else None)


def card(post):
    cover = post.get("cover") or {}
    img = (f'<img src="{html.escape(cover["image"])}" alt="{html.escape(cover.get("alt") or "")}" loading="lazy">'
           if cover.get("image") else '<span class="col-noimg"></span>')
    return f"""
        <a class="col-card" href="/columns/{post['slug']}/">
          <div class="col-img">{img}</div>
          <div class="col-text">
            <span class="col-date">{nice_date(post['date'])}</span>
            <h3>{html.escape(post['title'])}</h3>
            {f'<p>{html.escape(post["summary"])}</p>' if post.get('summary') else ''}
            <span class="col-by">By {html.escape(post.get('author') or 'Hoopslocale')}</span>
          </div>
        </a>"""


def media_item_html(item):
    """One video/podcast with its player, title, date and credit."""
    meta = [nice_date(item["date"]), LABELS.get(item["embed"]["kind"], "")]
    credit = f'<p class="media-credit">{html.escape(item["credit"])}</p>' if item.get("credit") else ""
    original = item["embed"]["url"]
    link = (f'<a class="media-link" href="{html.escape(original)}" target="_blank" rel="noopener">'
            f'Open on {LABELS.get(item["embed"]["kind"], "the original site")} &rarr;</a>'
            if original.startswith("http") else "")
    return f"""
        <article class="media-item media-{item['embed']['shape']}" data-group="{GROUPS.get(item['embed']['kind'], 'videos')}">
          {player_html(item['embed'], item['title'])}
          <div class="media-text">
            <span class="col-date">{' · '.join(m for m in meta if m)}</span>
            <h3>{html.escape(item['title'])}</h3>
            {f'<p>{html.escape(item["description"])}</p>' if item.get('description') else ''}
            {credit}{link}
          </div>
        </article>"""


def build_media(problems):
    """The Watch & Listen page and the homepage's latest videos/podcasts."""
    MEDIA_POSTS.mkdir(parents=True, exist_ok=True)
    items = []
    for path in sorted(MEDIA_POSTS.glob("*.md")):
        try:
            item = read_post(path)
        except Exception as problem:
            problems.append(f"{path.name}: {problem}")
            continue
        if item.get("draft"):
            continue
        embed = embed_for(item.get("file") or item.get("url"))
        if not embed:
            problems.append(f'{path.name}: "{item.get("url") or item.get("file")}" isn\'t a link this site can play '
                            "(TikTok, YouTube, Spotify, Apple Podcasts, or an uploaded MP3/MP4)")
            continue
        item["embed"] = embed
        items.append(item)
    items.sort(key=lambda i: i["date"].timestamp(), reverse=True)

    filters = "".join(
        f'<button data-filter="{key}"{" aria-selected=\"true\"" if key == "all" else ""}>{label}</button>'
        for key, label in [("all", "All"), ("videos", "Videos"), ("shorts", "Shorts &amp; TikToks"), ("podcasts", "Podcasts"), ("posts", "Social posts")])
    listing = "".join(media_item_html(i) for i in items) or '<p class="games-empty">Nothing here yet. Check back soon.</p>'
    (MEDIA_OUT / "index.html").write_text(page("Watch & Listen | Hoopslocale", "Videos, Shorts, TikToks and podcasts from Hoopslocale.", f"""
    <section class="section section-light subpage-top">
      <div class="wrap">
        <div class="section-head">
          <span class="eyebrow">Hoopslocale</span>
          <h1 class="page-title">Watch &amp; Listen</h1>
          <p class="lead">Videos, Shorts, TikToks, podcasts and social posts.</p>
        </div>
        <div class="league-tabs media-filters" role="tablist" aria-label="Filter">{filters}</div>
        <div class="media-grid">{listing}
        </div>
      </div>
    </section>
    <script>
      const grid = document.querySelector('.media-grid');
      document.querySelector('.media-filters').addEventListener('click', e => {{
        const b = e.target.closest('button'); if (!b) return;
        document.querySelectorAll('.media-filters button').forEach(x => x.setAttribute('aria-selected', x === b));
        grid.querySelectorAll('.media-item').forEach(i => i.hidden = b.dataset.filter !== 'all' && i.dataset.group !== b.dataset.filter);
      }});
    </script>""", "/media/"), encoding="utf-8")

    MEDIA_DATA.write_text(json.dumps([
        {"html": media_item_html(i)} for i in [i for i in items if i.get("homepage", True)][:HOMEPAGE_MEDIA_COUNT]
    ], ensure_ascii=False, indent=1), encoding="utf-8")
    return len(items)


def main():
    POSTS.mkdir(parents=True, exist_ok=True)
    posts, problems = [], []
    sources = [(path, None) for path in sorted(POSTS.glob("*.md"))]
    for folder, name in SERIES.items():
        sources += [(path, name) for path in sorted((SERIES_DIR / folder).glob("*.md"))]
    for path, series in sources:
        try:
            post = read_series_post(path, series) if series else read_post(path)
        except Exception as problem:
            problems.append(f"{path.name}: {problem}")
            continue
        if not post.get("draft") or PREVIEW_DRAFTS:
            posts.append(post)
    posts.sort(key=lambda p: p["date"].timestamp(), reverse=True)

    # Remove pages of columns that were deleted or turned into drafts.
    keep = {p["slug"] for p in posts} | {"posts"}
    for folder in OUT.iterdir():
        if folder.is_dir() and folder.name not in keep and (folder / "index.html").exists():
            shutil.rmtree(folder)

    for post in posts:
        folder = OUT / post["slug"]
        folder.mkdir(exist_ok=True)
        (folder / "index.html").write_text(column_page(post), encoding="utf-8")

    listing = "".join(card(p) for p in posts) or '<p class="games-empty">No columns yet. Check back soon.</p>'
    (OUT / "index.html").write_text(page("Columns | Hoopslocale", "Columns and takes from Hoopslocale.", f"""
    <section class="section section-light subpage-top">
      <div class="wrap">
        <div class="section-head">
          <span class="eyebrow">Hoopslocale</span>
          <h1 class="page-title">Columns</h1>
          <p class="lead">Longer takes on the games, the players and the storylines.</p>
        </div>
        <div class="col-grid">{listing}
        </div>
      </div>
    </section>""", "/columns/"), encoding="utf-8")

    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps([
        {"title": p["title"], "url": f"/columns/{p['slug']}/", "date": nice_date(p["date"]),
         "author": p.get("author") or "Hoopslocale", "summary": p.get("summary") or "",
         "image": (p.get("cover") or {}).get("image"), "alt": (p.get("cover") or {}).get("alt") or ""}
        for p in homepage_picks(posts)
    ], ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"Built {len(posts)} column page(s) in {OUT}")
    print(f"Built Watch & Listen with {build_media(problems)} video(s)/podcast(s) in {MEDIA_OUT}")
    for problem in problems:
        print(f"  Problem: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
