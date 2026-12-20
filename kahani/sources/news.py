"""News headlines about the brand from Google News RSS (free, no key). India edition by default."""

from __future__ import annotations

import hashlib
import html
import re
import xml.etree.ElementTree as ET
from urllib.parse import quote_plus

import requests

from ..schema import Mention


def google_news(brand: str, limit: int = 50, hl: str = "en-IN", gl: str = "IN",
                terms: list[str] | None = None) -> list[Mention]:
    q = " OR ".join(f'"{t}"' for t in (terms or [brand]))
    url = (f"https://news.google.com/rss/search?q={quote_plus(q)}"
           f"&hl={hl}&gl={gl}&ceid={gl}:{hl.split('-')[0]}")
    r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0 (compatible; KahaniBot/0.1)"})
    r.raise_for_status()
    return parse_rss(r.text, limit)


def parse_rss(xml_text: str, limit: int) -> list[Mention]:
    root = ET.fromstring(xml_text)
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        desc = re.sub(r"<[^>]+>", " ", html.unescape(item.findtext("description") or ""))
        desc = re.sub(r"\s+", " ", desc).strip()
        link = item.findtext("link") or ""
        text = title if not desc or desc.startswith(title[:40]) else f"{title}. {desc}"
        out.append(Mention(
            id="news-" + hashlib.sha1(link.encode()).hexdigest()[:12], text=text[:1000],
            source="news", author=item.findtext("source") or None, url=link,
            published_at=item.findtext("pubDate")))
        if len(out) >= limit:
            break
    return out
