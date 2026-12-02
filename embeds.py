"""
Turns a link (YouTube, TikTok, Spotify, Apple Podcasts) or an uploaded audio/video file
into a player for the website.

    embed_for("https://youtu.be/abc123")  ->  {"kind": "youtube", "src": "...", "shape": "wide", ...}
    player_html(embed)                    ->  the <iframe>/<audio>/<video> HTML

Supported:
  YouTube   videos, Shorts, live streams, playlists (youtube.com, youtu.be, m.youtube.com)
  TikTok    video links (tiktok.com/@name/video/123...), and short links (vm.tiktok.com/...)
  Spotify   podcast episodes and shows, tracks, playlists (open.spotify.com)
  Apple     podcast shows and episodes (podcasts.apple.com)
  Instagram posts and reels (instagram.com/p/..., /reel/...)  - shown as the official Instagram post
  Facebook  posts, photos and videos/reels from pages (facebook.com/..., fb.watch/...)
  X         posts (x.com/name/status/123... or twitter.com/...)  - shown as the official X post
  Files     .mp3 .m4a .wav .ogg (audio) and .mp4 .webm .mov (video) uploaded in the editor
"""

import html
import re
from urllib.parse import parse_qs, quote, urlparse

import requests

AUDIO_EXT = (".mp3", ".m4a", ".wav", ".ogg", ".aac")
VIDEO_EXT = (".mp4", ".webm", ".mov", ".m4v")

LABELS = {
    "youtube": "YouTube", "short": "YouTube Short", "tiktok": "TikTok", "spotify": "Spotify",
    "apple": "Apple Podcasts", "audio": "Audio", "video": "Video",
    "instagram": "Instagram", "facebook": "Facebook", "facebook-video": "Facebook", "x": "X",
}
# Which filter each kind belongs to on the Watch & Listen page
GROUPS = {"youtube": "videos", "video": "videos", "short": "shorts", "tiktok": "shorts",
          "spotify": "podcasts", "apple": "podcasts", "audio": "podcasts",
          "instagram": "posts", "facebook": "posts", "facebook-video": "videos", "x": "posts"}


def _resolve_short_link(url):
    """vm.tiktok.com/xyz -> the full tiktok.com/@name/video/123 address (needs internet)."""
    try:
        return requests.head(url, allow_redirects=True, timeout=15,
                             headers={"User-Agent": "Mozilla/5.0"}).url
    except requests.RequestException:
        return url


def embed_for(url):
    """Describe how to show this link as a player, or None if it isn't a supported link."""
    if not url:
        return None
    url = url.strip()
    lower = urlparse(url).path.lower()

    # Uploaded files (from the editor) or direct links to audio/video files
    if lower.endswith(AUDIO_EXT):
        return {"kind": "audio", "src": url, "shape": "audio", "url": url}
    if lower.endswith(VIDEO_EXT):
        return {"kind": "video", "src": url, "shape": "wide", "url": url}

    parts = urlparse(url if "://" in url else "https://" + url)
    host = parts.netloc.lower().removeprefix("www.").removeprefix("m.")
    path = parts.path
    query = parse_qs(parts.query)

    # YouTube
    if host in ("youtube.com", "youtu.be", "youtube-nocookie.com", "music.youtube.com"):
        start = ""
        t = (query.get("t") or query.get("start") or [""])[0]
        if t:
            seconds = sum(int(n) * m for n, m in zip(reversed(re.findall(r"\d+", t)), (1, 60, 3600)))
            start = f"?start={seconds}"
        if host == "youtu.be":
            video_id = path.strip("/").split("/")[0]
        elif path.startswith("/shorts/"):
            video_id = path.split("/")[2]
            return {"kind": "short", "src": f"https://www.youtube-nocookie.com/embed/{video_id}",
                    "shape": "tall", "url": url}
        elif path.startswith(("/live/", "/embed/")):
            video_id = path.split("/")[2]
        elif path == "/playlist" and query.get("list"):
            return {"kind": "youtube", "src": f"https://www.youtube-nocookie.com/embed/videoseries?list={query['list'][0]}",
                    "shape": "wide", "url": url}
        else:
            video_id = (query.get("v") or [""])[0]
        if re.fullmatch(r"[\w-]{6,}", video_id or ""):
            return {"kind": "youtube", "src": f"https://www.youtube-nocookie.com/embed/{video_id}{start}",
                    "shape": "wide", "url": url}
        return None

    # TikTok
    if host in ("vm.tiktok.com", "vt.tiktok.com") or (host == "tiktok.com" and path.startswith("/t/")):
        resolved = _resolve_short_link(url)
        return embed_for(resolved) if resolved != url else None
    if host == "tiktok.com":
        match = re.search(r"/video/(\d+)", path)
        if match:
            return {"kind": "tiktok", "src": f"https://www.tiktok.com/embed/v2/{match.group(1)}",
                    "shape": "tiktok", "url": url}
        return None

    # Spotify
    if host == "open.spotify.com":
        match = re.search(r"/(episode|show|track|album|playlist)/(\w+)", path)
        if match:
            kind, item = match.groups()
            return {"kind": "spotify", "src": f"https://open.spotify.com/embed/{kind}/{item}",
                    "shape": "spotify-episode" if kind in ("episode", "track") else "spotify-show", "url": url}
        return None

    # Instagram (official embed: the post stays on Instagram, credited to its account)
    if host in ("instagram.com", "instagr.am"):
        match = re.match(r"/(?:[\w.]+/)?(p|reel|reels|tv)/([\w-]+)", path)
        if match:
            kind = "reel" if match.group(1).startswith("reel") else match.group(1)
            return {"kind": "instagram", "src": f"https://www.instagram.com/{kind}/{match.group(2)}/",
                    "shape": "social", "url": url}
        return None

    # X / Twitter (official embed)
    if host in ("x.com", "twitter.com", "mobile.twitter.com", "mobile.x.com"):
        match = re.match(r"/([\w]+)/status(?:es)?/(\d+)", path)
        if match:
            return {"kind": "x", "src": f"https://twitter.com/{match.group(1)}/status/{match.group(2)}",
                    "shape": "social", "url": url}
        return None

    # Facebook (Facebook's own embed plugin; works for public posts from pages)
    if host in ("facebook.com", "web.facebook.com", "fb.watch", "fb.com"):
        if host == "fb.watch" or re.search(r"/(videos|watch|reel|share/v|share/r)(/|$)", path):
            return {"kind": "facebook-video",
                    "src": "https://www.facebook.com/plugins/video.php?show_text=false&width=560&href=" + quote(url, safe=""),
                    "shape": "wide", "url": url}
        if path.strip("/"):
            return {"kind": "facebook",
                    "src": "https://www.facebook.com/plugins/post.php?show_text=true&width=500&href=" + quote(url, safe=""),
                    "shape": "facebook", "url": url}
        return None

    # Apple Podcasts
    if host == "podcasts.apple.com":
        episode = "i" in query
        return {"kind": "apple", "src": "https://embed.podcasts.apple.com" + path + (f"?i={query['i'][0]}" if episode else ""),
                "shape": "apple-episode" if episode else "apple-show", "url": url}

    return None


def player_html(embed, title=""):
    """The HTML for a player. Iframes load only when scrolled into view."""
    t = html.escape(title or LABELS.get(embed["kind"], "Media"))
    src = html.escape(embed["src"])
    shape = embed["shape"]
    if embed["kind"] == "audio":
        return f'<div class="embed embed-audio"><audio controls preload="none" src="{src}" title="{t}"></audio></div>'
    if embed["kind"] == "instagram":
        # Instagram's official embed code; /embeds.js turns it into the post (with photo, caption and credit)
        return (f'<div class="embed-social"><blockquote class="instagram-media" data-instgrm-captioned '
                f'data-instgrm-permalink="{src}" data-instgrm-version="14">'
                f'<a href="{src}" target="_blank" rel="noopener">View this post on Instagram</a></blockquote></div>')
    if embed["kind"] == "x":
        return (f'<div class="embed-social"><blockquote class="twitter-tweet" data-dnt="true" data-theme="light">'
                f'<a href="{src}">View this post on X</a></blockquote></div>')
    if embed["kind"] == "video":
        return f'<div class="embed embed-wide"><video controls preload="metadata" src="{src}" title="{t}"></video></div>'
    allow = "autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture"
    return (f'<div class="embed embed-{shape}"><iframe src="{src}" title="{t}" loading="lazy" '
            f'allow="{allow}" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe></div>')


def auto_embed_markdown(text):
    """In a column, a link alone on its own line becomes a player."""
    def replace(match):
        embed = embed_for(match.group(1))
        return f"\n{player_html(embed)}\n" if embed else match.group(0)
    return re.sub(r"(?m)^[ \t]*<?(https?://[^\s<>]+)>?[ \t]*$", replace, text)
