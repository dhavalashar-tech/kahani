"""Platforms without an open official API (Instagram, Facebook, Amazon, Flipkart, Google Maps
reviews, Reddit) are read through Apify actors: hosted scrapers of public pages, billed per result
(roughly $2 per 1,000 comments; Apify's free plan includes $5 a month).

Each preset names the actor and builds its input. Actors are third-party code that can change:
if one stops working, swap its id here or set KAHANI_APIFY_<PLATFORM>=owner/actor-name.
Read the platform's terms before using its data commercially.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Callable

from apify_client import ApifyClient

from ..schema import Mention

MAX_USD_PER_RUN = Decimal(os.getenv("KAHANI_APIFY_MAX_USD", "2"))


@dataclass
class Preset:
    actor: str
    build_input: Callable[[list[str], int], dict]  # (urls or search terms, limit) -> actor input
    text_fields: tuple[str, ...] = ("text", "body", "comment", "reviewText", "review", "content", "caption", "title")


LINK_PRESETS: dict[str, Preset] = {
    # input keys checked against each actor's Apify page (Dec 2026)
    "instagram": Preset("apify/instagram-comment-scraper",
                        lambda urls, n: {"directUrls": urls, "resultsLimit": n}),
    "facebook": Preset("apify/facebook-comments-scraper",
                       lambda urls, n: {"startUrls": [{"url": u} for u in urls], "resultsLimit": n}),
    "amazon": Preset("junglee/amazon-reviews-scraper",
                     lambda urls, n: {"productUrls": [{"url": u} for u in urls], "maxReviews": n,
                                      "filterByRatings": ["allStars"]},
                     ("reviewDescription", "reviewText", "text", "body", "reviewTitle")),
    "flipkart": Preset("khadinakbar/flipkart-reviews-scraper",
                       lambda urls, n: {"productUrls": urls, "maxReviews": n, "sortBy": "MOST_RECENT"},
                       ("body", "text", "title")),
    "google_maps": Preset("compass/google-maps-reviews-scraper",
                          lambda urls, n: {"startUrls": [{"url": u} for u in urls], "maxReviews": n,
                                           "language": "en"}),
    "reddit": Preset("trudax/reddit-scraper-lite",
                     lambda urls, n: {"startUrls": [{"url": u} for u in urls], "maxItems": n,
                                      "maxComments": n, "skipCommunity": True}),
}

SEARCH_PRESETS: dict[str, Preset] = {
    "reddit": Preset("trudax/reddit-scraper-lite",
                     lambda terms, n: {"searches": terms, "searchPosts": True, "searchComments": True,
                                       "searchCommunities": False, "maxItems": n, "maxPostCount": n,
                                       "maxComments": 20, "sort": "new", "time": "month",
                                       "skipCommunity": True}),
    "instagram": Preset("apify/instagram-hashtag-scraper",
                        lambda terms, n: {"hashtags": [t.replace(" ", "").lower() for t in terms],
                                          "resultsLimit": n},
                        ("caption", "text")),
}


def _actor_id(platform: str, preset: Preset) -> str:
    return os.getenv(f"KAHANI_APIFY_{platform.upper()}", preset.actor)


def pick_text(item: dict, fields: tuple[str, ...]) -> str:
    parts = []
    for f in fields:
        v = item.get(f)
        if isinstance(v, str) and v.strip() and v.strip() not in parts:
            parts.append(v.strip())
            if f not in ("title", "reviewTitle"):
                break
    return " — ".join(parts)


def to_mentions(items: list[dict], source: str, fields: tuple[str, ...]) -> list[Mention]:
    out = []
    for it in items:
        if it.get("dataType") in ("community", "user"):
            continue
        text = pick_text(it, fields)
        if not text:
            continue
        raw_id = str(it.get("id") or it.get("reviewId") or it.get("url") or text)
        author = next((it[k] for k in ("ownerUsername", "author", "username", "profileName", "name")
                       if isinstance(it.get(k), str) and it[k]), None)
        out.append(Mention(
            id=f"{source}-" + hashlib.sha1(raw_id.encode()).hexdigest()[:12],
            text=text[:2000], source=source, author=str(author) if author else None,
            url=it.get("url") or it.get("postUrl") or it.get("reviewUrl") or it.get("inputUrl"),
            published_at=str(it.get("timestamp") or it.get("date") or it.get("publishedAtDate")
                             or it.get("createdAt") or it.get("reviewDate") or "") or None,
        ))
    return out


def run_actor(actor: str, run_input: dict, token: str, limit: int) -> list[dict]:
    client = ApifyClient(token)
    run = client.actor(actor).call(run_input=run_input, max_items=limit,
                                   max_total_charge_usd=MAX_USD_PER_RUN,
                                   wait_duration=timedelta(minutes=8), logger=None)
    if run is None:
        raise RuntimeError(f"Apify actor {actor} did not start")
    if run.status not in ("SUCCEEDED",):
        raise RuntimeError(f"Apify actor {actor} ended with status {run.status}")
    return list(client.dataset(run.default_dataset_id).list_items(limit=limit).items)


def from_links(platform: str, urls: list[str], token: str, limit: int = 100) -> list[Mention]:
    p = LINK_PRESETS[platform]
    items = run_actor(_actor_id(platform, p), p.build_input(urls, limit), token, limit * max(1, len(urls)))
    return to_mentions(items, platform, p.text_fields)


def search(platform: str, brand: str, token: str, limit: int = 100, terms: list[str] | None = None) -> list[Mention]:
    p = SEARCH_PRESETS[platform]
    items = run_actor(_actor_id(platform + "_search", p), p.build_input(terms or [brand], limit), token, limit)
    return to_mentions(items, platform, p.text_fields)


def custom(actor: str, run_input: dict, token: str, source: str, limit: int = 200) -> list[Mention]:
    """Any Apify actor, for platforms without a preset (Quora, Myntra, Nykaa, TikTok...)."""
    items = run_actor(actor, run_input, token, limit)
    return to_mentions(items, source or "other", Preset(actor, lambda *_: {}).text_fields)
