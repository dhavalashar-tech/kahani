"""Where mentions come from.

Two ways in:
  search_brand(brand, platforms)  -> find what people say about the brand on each platform
  fetch_links(urls)               -> read comments/reviews under specific posts, videos, products, places

Every source turns on only when its key is set, so a missing key skips that platform with a note
instead of failing the whole run.

| Platform        | How                         | Key                |
|-----------------|-----------------------------|--------------------|
| YouTube         | YouTube Data API (official) | YOUTUBE_API_KEY    |
| X / Twitter     | X API v2 recent search      | X_BEARER_TOKEN     |
| News            | Google News RSS             | none               |
| Instagram, Facebook, Amazon, Google Maps reviews, Reddit, Flipkart, any other site
                  | Apify actors (public pages) | APIFY_TOKEN        |
"""

from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .. import sponsorship
from ..schema import Mention, PostInfo
from . import apify, news, x_api, yt_api


class SourceError(RuntimeError):
    pass


@dataclass
class Fetched:
    mentions: list[Mention] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # skipped platforms, errors, counts


SEARCH_PLATFORMS = {
    "youtube": "YouTube (comments on top videos)",
    "x": "X / Twitter (last 7 days)",
    "news": "News (Google News)",
    "reddit": "Reddit (via Apify)",
    "instagram": "Instagram hashtag posts (via Apify)",
}


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


# ---------------- search by brand ----------------


def _video_posts(ids: list[str], key: str, brand: str | None) -> tuple[dict[str, PostInfo], str | None]:
    """Video details + paid-promotion check. A failure here must not stop the comments."""
    try:
        infos = yt_api.fetch_videos_info(ids, key)
    except Exception as e:  # noqa: BLE001
        return {}, f"YouTube: could not check videos for paid promotion ({str(e)[:120]})"
    return {vid: sponsorship.classify(info, brand) for vid, info in infos.items()}, None


def _paid_note(posts: dict[str, PostInfo]) -> list[str]:
    paid = [p for p in posts.values() if p.paid != "organic"]
    return [f"YouTube: {len(paid)} of {len(posts)} videos look like paid promotions"] if paid else []


def _search_one(platform: str, brand: str, limit: int, terms: list[str] | None = None) -> Fetched:
    terms = [t.strip() for t in (terms or []) if t.strip()] or [brand]
    out = Fetched()
    if platform == "youtube":
        key = _env("YOUTUBE_API_KEY")
        if not key:
            return Fetched(notes=["YouTube skipped: add YOUTUBE_API_KEY"])
        videos = yt_api.search_videos(" | ".join(terms), key, max_videos=5)
        posts, err = _video_posts([v["id"] for v in videos], key, brand)
        per_video = max(10, limit // max(1, len(videos)))
        for v in videos:
            for c in yt_api.fetch_comments(v["id"], key, max_comments=per_video, include_replies=False):
                out.mentions.append(Mention(
                    id=f"yt-{c.id}", text=c.text, source="youtube", author=c.author,
                    url=f"https://www.youtube.com/watch?v={v['id']}", published_at=c.published_at,
                    post=posts.get(v["id"])))
        out.notes.append(f"YouTube: {len(out.mentions)} comments from {len(videos)} videos")
        out.notes += _paid_note(posts) + ([err] if err else [])
    elif platform == "x":
        token = _env("X_BEARER_TOKEN")
        if not token:
            return Fetched(notes=["X skipped: add X_BEARER_TOKEN"])
        out.mentions = x_api.search_recent(brand, token, limit=limit, terms=terms)
        out.notes.append(f"X: {len(out.mentions)} posts")
    elif platform == "news":
        out.mentions = news.google_news(brand, limit=limit, terms=terms)
        out.notes.append(f"News: {len(out.mentions)} headlines")
    elif platform in ("reddit", "instagram"):
        token = _env("APIFY_TOKEN")
        if not token:
            return Fetched(notes=[f"{platform.title()} skipped: add APIFY_TOKEN"])
        out.mentions = apify.search(platform, brand, token, limit=limit, terms=terms)
        out.notes.append(f"{platform.title()}: {len(out.mentions)} items")
    else:
        out.notes.append(f"Unknown platform {platform}")
    return out


def search_brand(brand: str, platforms: list[str], limit_per_platform: int = 100,
                 terms: list[str] | None = None) -> Fetched:
    """terms: what to search for instead of the bare brand name (e.g. "boAt earbuds" when the brand is
    also an everyday word). Defaults to the brand name."""
    total = Fetched()
    with ThreadPoolExecutor(max_workers=len(platforms) or 1) as pool:
        futures = {p: pool.submit(_search_one, p, brand, limit_per_platform, terms) for p in platforms}
        for p, f in futures.items():
            try:
                r = f.result()
            except Exception as e:  # one platform failing must not sink the others
                r = Fetched(notes=[f"{p}: failed ({str(e)[:160]})"])
            total.mentions += r.mentions
            total.notes += r.notes
    return total


# ---------------- specific links ----------------

LINK_PATTERNS = [
    ("youtube", re.compile(r"(youtube\.com|youtu\.be)/", re.I)),
    ("instagram", re.compile(r"instagram\.com/(p|reel|reels|tv)/", re.I)),
    ("facebook", re.compile(r"(facebook\.com|fb\.watch)/", re.I)),
    ("amazon", re.compile(r"(amazon\.[a-z.]+|amzn\.(in|to|eu))/", re.I)),
    ("flipkart", re.compile(r"flipkart\.com/", re.I)),
    ("google_maps", re.compile(r"(google\.[a-z.]+/maps|maps\.app\.goo\.gl|goo\.gl/maps)", re.I)),
    ("x", re.compile(r"(twitter\.com|x\.com)/[^/]+/status/", re.I)),
    ("reddit", re.compile(r"reddit\.com/r/[^/]+/comments/", re.I)),
]


def detect_platform(url: str) -> str | None:
    for name, pat in LINK_PATTERNS:
        if pat.search(url):
            return name
    return None


def fetch_links(urls: list[str], limit_per_link: int = 100, brand: str | None = None) -> Fetched:
    out = Fetched()
    groups: dict[str, list[str]] = {}
    for u in (u.strip() for u in urls):
        if not u:
            continue
        p = detect_platform(u)
        if not p:
            out.notes.append(f"Not a supported link: {u}")
            continue
        groups.setdefault(p, []).append(u)

    for platform, links in groups.items():
        try:
            if platform == "youtube":
                key = _env("YOUTUBE_API_KEY")
                if not key:
                    out.notes.append("YouTube links skipped: add YOUTUBE_API_KEY")
                    continue
                n0 = len(out.mentions)
                vids = [yt_api.extract_video_id(u) for u in links]
                posts, err = _video_posts(vids, key, brand)
                for vid in vids:
                    for c in yt_api.fetch_comments(vid, key, max_comments=limit_per_link):
                        out.mentions.append(Mention(
                            id=f"yt-{c.id}", text=c.text, source="youtube", author=c.author,
                            url=f"https://www.youtube.com/watch?v={vid}", published_at=c.published_at,
                            post=posts.get(vid)))
                out.notes.append(f"YouTube: {len(out.mentions) - n0} comments from {len(links)} video(s)")
                out.notes += _paid_note(posts) + ([err] if err else [])
            elif platform == "x":
                token = _env("X_BEARER_TOKEN")
                if not token:
                    out.notes.append("X links skipped: add X_BEARER_TOKEN")
                    continue
                n0 = len(out.mentions)
                for u in links:
                    out.mentions += x_api.replies_to(u, token, limit=limit_per_link)
                out.notes.append(f"X: {len(out.mentions) - n0} replies")
            else:
                token = _env("APIFY_TOKEN")
                if not token:
                    out.notes.append(f"{platform} links skipped: add APIFY_TOKEN")
                    continue
                got = apify.from_links(platform, links, token, limit=limit_per_link)
                out.mentions += got
                out.notes.append(f"{platform}: {len(got)} items from {len(links)} link(s)")
        except Exception as e:
            out.notes.append(f"{platform}: failed ({str(e)[:160]})")
    return out


def dedupe(mentions: list[Mention]) -> list[Mention]:
    seen, out = set(), []
    for m in mentions:
        key = (m.source, re.sub(r"\s+", " ", m.text.strip().lower()))
        if m.text.strip() and m.id not in seen and key not in seen:
            seen.add(m.id)
            seen.add(key)
            out.append(m)
    return out


__all__ = ["Fetched", "SEARCH_PLATFORMS", "SourceError", "detect_platform", "dedupe",
           "fetch_links", "search_brand", "apify"]
