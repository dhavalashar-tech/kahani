"""Offline tests for the platform connectors: every network call is mocked."""

import kahani.sources as sources
from kahani.sources import apify, detect_platform, fetch_links, news, search_brand, x_api, yt_api


def test_detect_platform():
    cases = {
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ": "youtube",
        "https://youtu.be/dQw4w9WgXcQ": "youtube",
        "https://www.instagram.com/reel/Cabc123/": "instagram",
        "https://www.facebook.com/brand/posts/123": "facebook",
        "https://www.amazon.in/dp/B0CWXNS552": "amazon",
        "https://www.flipkart.com/x/p/itm123?pid=ABC": "flipkart",
        "https://maps.app.goo.gl/abc": "google_maps",
        "https://x.com/someone/status/1790000000000000000": "x",
        "https://www.reddit.com/r/india/comments/abc/title/": "reddit",
        "https://example.com/page": None,
    }
    for url, want in cases.items():
        assert detect_platform(url) == want, url


def test_missing_keys_are_skipped_not_fatal(monkeypatch):
    for k in ("YOUTUBE_API_KEY", "X_BEARER_TOKEN", "APIFY_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(news, "google_news", lambda brand, limit, **_: [])
    r = search_brand("Chaiwala", ["youtube", "x", "reddit", "news"], 10)
    assert r.mentions == []
    assert any("YouTube skipped" in n for n in r.notes)
    assert any("X skipped" in n for n in r.notes)
    assert any("Reddit skipped" in n for n in r.notes)


def test_news_rss_parse():
    xml = """<rss><channel>
      <item><title>Chaiwala Co. raises prices</title><link>https://n.example/1</link>
        <description>&lt;a href="x"&gt;Chaiwala Co. raises prices&lt;/a&gt; Mint</description>
        <pubDate>Mon, 07 Dec 2026 10:00:00 GMT</pubDate><source>Mint</source></item>
      <item><title>Second</title><link>https://n.example/2</link></item>
    </channel></rss>"""
    ms = news.parse_rss(xml, 10)
    assert len(ms) == 2 and ms[0].source == "news" and ms[0].author == "Mint"
    assert ms[0].text.startswith("Chaiwala Co. raises prices")


class _Resp:
    def __init__(self, data, code=200):
        self._d, self.status_code = data, code

    def json(self):
        return self._d

    def raise_for_status(self):
        pass


def test_x_search_paginates(monkeypatch):
    pages = [
        {"data": [{"id": "1", "text": "love it", "author_id": "u1"}],
         "includes": {"users": [{"id": "u1", "username": "a"}]}, "meta": {"next_token": "n"}},
        {"data": [{"id": "2", "text": "bakwas", "author_id": "u2"}],
         "includes": {"users": [{"id": "u2", "username": "b"}]}, "meta": {}},
    ]
    calls = []

    def fake_get(self, url, params=None, timeout=None):
        calls.append(dict(params))
        return _Resp(pages[len(calls) - 1])

    monkeypatch.setattr(x_api.requests.Session, "get", fake_get)
    ms = x_api.search_recent("Chaiwala", "tok", limit=50)
    assert [m.id for m in ms] == ["x-1", "x-2"]
    assert calls[0]["query"] == '"Chaiwala" -is:retweet' and calls[1]["next_token"] == "n"
    assert ms[1].url == "https://x.com/b/status/2"


def test_apify_links_map_fields(monkeypatch):
    seen = {}

    def fake_run(actor, run_input, token, limit):
        seen.update(actor=actor, input=run_input)
        return [
            {"id": "c1", "text": "Price zyada hai", "ownerUsername": "riya", "timestamp": "2026-12-01"},
            {"id": "c2", "text": ""},  # empty, dropped
        ]

    monkeypatch.setattr(apify, "run_actor", fake_run)
    ms = apify.from_links("instagram", ["https://www.instagram.com/p/abc/"], "tok", limit=20)
    assert seen["actor"] == "apify/instagram-comment-scraper"
    assert seen["input"] == {"directUrls": ["https://www.instagram.com/p/abc/"], "resultsLimit": 20}
    assert len(ms) == 1 and ms[0].author == "riya" and ms[0].source == "instagram"


def test_apify_amazon_review_text(monkeypatch):
    monkeypatch.setattr(apify, "run_actor", lambda *a: [
        {"reviewId": "r1", "reviewTitle": "Too sweet", "reviewDescription": "Sugar bahut hai", "author": "x"}])
    ms = apify.from_links("amazon", ["https://www.amazon.in/dp/B0"], "tok")
    assert ms[0].text == "Sugar bahut hai"


def test_apify_reddit_skips_communities(monkeypatch):
    monkeypatch.setattr(apify, "run_actor", lambda *a: [
        {"dataType": "community", "description": "r/india"},
        {"dataType": "post", "id": "p1", "title": "Chaiwala review", "body": "Decent chai"},
    ])
    ms = apify.search("reddit", "Chaiwala", "tok")
    assert len(ms) == 1 and "Decent chai" in ms[0].text


def test_fetch_links_routes_by_platform(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "tok")
    monkeypatch.setenv("YOUTUBE_API_KEY", "yk")
    monkeypatch.setattr(apify, "from_links",
                        lambda p, urls, token, limit: [sources.Mention(id=f"{p}-1", text="ok", source=p)])
    monkeypatch.setattr(yt_api, "fetch_comments", lambda vid, key, max_comments: [
        yt_api.Comment(id="c", author="a", text="mast", likes=0, reply_count=0, published_at="")])
    r = fetch_links([
        "https://youtu.be/dQw4w9WgXcQ",
        "https://www.amazon.in/dp/B0",
        "https://www.flipkart.com/x/p/itm1",
        "https://example.com/nope",
    ], 10)
    assert sorted(m.source for m in r.mentions) == ["amazon", "flipkart", "youtube"]
    assert any("Not a supported link" in n for n in r.notes)


def test_one_platform_failing_keeps_others(monkeypatch):
    monkeypatch.setenv("X_BEARER_TOKEN", "t")

    def boom(*a, **k):
        raise RuntimeError("X token not accepted")

    monkeypatch.setattr(x_api, "search_recent", boom)
    monkeypatch.setattr(news, "google_news",
                        lambda brand, limit, **_: [sources.Mention(id="n1", text="headline", source="news")])
    r = search_brand("b", ["x", "news"], 10)
    assert [m.id for m in r.mentions] == ["n1"]
    assert any("x: failed" in n for n in r.notes)


def test_dedupe():
    M = sources.Mention
    ms = [M(id="1", text="Same text", source="x"), M(id="2", text="same  text", source="x"),
          M(id="3", text="Same text", source="news"), M(id="4", text="  ", source="x")]
    assert [m.id for m in sources.dedupe(ms)] == ["1", "3"]
