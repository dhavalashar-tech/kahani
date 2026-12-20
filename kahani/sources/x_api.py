"""X (Twitter) API v2 recent search. Pay-per-use: about $0.005 per post read (docs.x.com pricing).
Recent search covers the last 7 days."""

from __future__ import annotations

import re

import requests

from ..schema import Mention

API = "https://api.x.com/2/tweets/search/recent"


def _search(query: str, token: str, limit: int) -> list[Mention]:
    out: list[Mention] = []
    params = {
        "query": query,
        "max_results": max(10, min(100, limit)),
        "tweet.fields": "created_at,lang,author_id",
        "expansions": "author_id",
        "user.fields": "username",
    }
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {token}"
    while len(out) < limit:
        r = s.get(API, params=params, timeout=30)
        if r.status_code == 401:
            raise RuntimeError("X token not accepted")
        if r.status_code == 402 or r.status_code == 403:
            raise RuntimeError("X account has no credits or no access to search")
        if r.status_code == 429:
            raise RuntimeError("X rate limit hit, try later")
        r.raise_for_status()
        data = r.json()
        users = {u["id"]: u.get("username", "") for u in data.get("includes", {}).get("users", [])}
        for t in data.get("data", []):
            user = users.get(t.get("author_id"), "")
            out.append(Mention(
                id=f"x-{t['id']}", text=t.get("text", ""), source="x", author=user,
                url=f"https://x.com/{user or 'i'}/status/{t['id']}", published_at=t.get("created_at")))
        nxt = data.get("meta", {}).get("next_token")
        if not nxt:
            break
        params["next_token"] = nxt
    return out[:limit]


def search_recent(brand: str, token: str, limit: int = 100, terms: list[str] | None = None) -> list[Mention]:
    words = [f'"{t}"' for t in (terms or [brand])]
    query = words[0] if len(words) == 1 else f"({' OR '.join(words)})"
    return _search(f"{query} -is:retweet", token, limit)


def replies_to(url: str, token: str, limit: int = 100) -> list[Mention]:
    m = re.search(r"/status/(\d+)", url)
    if not m:
        raise ValueError(f"no post id in {url}")
    return _search(f"conversation_id:{m.group(1)} -is:retweet", token, limit)
