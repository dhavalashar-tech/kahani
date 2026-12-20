"""Offline tests for the brand pitch report: sources and LLMs are stubbed."""

import csv
from pathlib import Path

from fastapi.testclient import TestClient

import kahani.report as report
from api import app
from kahani.engine import analyze
from kahani.report import Narrative, ReportRequest, build_report, compose
from kahani.report_render import to_html, to_markdown
from kahani.schema import AnalyzeRequest, Mention
from kahani.sources import Fetched

SAMPLE = Path(__file__).parent.parent / "samples" / "chai_comments.csv"
client = TestClient(app)


def _mentions():
    with open(SAMPLE, encoding="utf-8") as f:
        return [Mention(id=r["id"], text=r["text"], source=r["source"]) for r in csv.DictReader(f)]


def _stub_sources(monkeypatch, mentions=None):
    seen = {}

    def fake_search(brand, platforms, limit, terms=None):
        seen["platforms"] = platforms
        return Fetched(mentions=list(mentions if mentions is not None else _mentions()),
                       notes=["YouTube: 18 comments from 3 videos", "X skipped: add X_BEARER_TOKEN"])

    monkeypatch.setattr(report, "search_brand", fake_search)
    return seen


def test_mock_report_from_counts(monkeypatch):
    seen = _stub_sources(monkeypatch)
    r = build_report(ReportRequest(brand="Chaiwala Co.", provider="mock"))
    assert seen["platforms"] == report.ALL_PLATFORMS  # every platform by default
    assert r.written_by == "counts" and r.stats.total == 18
    assert r.praise or r.complaints
    assert {p.platform for p in r.platforms} >= {"youtube"}
    assert any("X skipped" in n for n in r.coverage)
    for t in r.praise + r.complaints:
        assert t.quotes and t.mentions >= len(t.quotes)


def test_llm_writeup_drops_invented_ids(monkeypatch):
    res = analyze(AnalyzeRequest(brand="Chaiwala Co.", provider="mock", mentions=_mentions()))
    res.provider = "claude"  # pretend the labels came from Claude so the write-up step runs
    real = res.mentions[0].id

    def fake_write(brand, ctx, stats, items, provider, sponsored=None):
        return Narrative(
            headline="People love the taste but not the price.",
            summary="Mostly positive.",
            praise=[{"title": "Taste", "detail": "Loved.", "mention_ids": [real, "made-up-id"]}],
            complaints=[{"title": "Ghost", "detail": "No evidence.", "mention_ids": ["nope"]}],
            objections=[{"title": "Price", "detail": "Too costly.", "mention_ids": [real], "answer": "Show cost per cup."}],
            pitch_angles=["Cost-per-cup video"],
        ), "claude"

    monkeypatch.setattr(report, "write_narrative", fake_write)
    r = compose(res, None, [])
    assert r.written_by == "claude"
    assert r.praise[0].mentions == 1 and r.praise[0].quotes[0].text == res.mentions[0].text
    assert r.complaints == []  # a theme with only invented ids is dropped
    assert r.objections[0].answer == "Show cost per cup."


def test_writeup_failure_falls_back(monkeypatch):
    res = analyze(AnalyzeRequest(brand="Chaiwala Co.", provider="mock", mentions=_mentions()))
    res.provider = "claude"

    def boom(*a, **k):
        raise RuntimeError("no key")

    monkeypatch.setattr(report, "write_narrative", boom)
    r = compose(res)
    assert r.written_by == "counts" and any("Write-up step failed" in e for e in r.errors)


def test_render_escapes_and_exports(monkeypatch):
    evil = Mention(id="x1", text="<script>alert(1)</script> bakwas price", source="youtube")
    _stub_sources(monkeypatch, _mentions() + [evil])
    r = build_report(ReportRequest(brand="Chai <b>", provider="mock"))
    html = to_html(r)
    assert "<script>alert" not in html and "Chai &lt;b&gt;" in html
    assert "What stops people from buying" in html
    md = to_markdown(r)
    assert md.startswith("# Chai <b>: what people say online")


def test_no_mentions(monkeypatch):
    _stub_sources(monkeypatch, [])
    r = build_report(ReportRequest(brand="Nobody", provider="mock"))
    assert r.stats.total == 0 and any("No mentions" in e for e in r.errors)
    assert to_html(r)


def test_api_report_formats(monkeypatch):
    _stub_sources(monkeypatch)
    body = {"brand": "Chaiwala Co.", "provider": "mock"}
    j = client.post("/v1/report", json=body)
    assert j.status_code == 200 and j.json()["stats"]["total"] == 18
    h = client.post("/v1/report?format=html", json=body)
    assert h.status_code == 200 and h.headers["content-type"].startswith("text/html")
    m = client.post("/v1/report?format=md", json=body)
    assert m.status_code == 200 and "## What people praise" in m.text


def test_off_topic_results_say_so(monkeypatch):
    """'boat' the brand vs boats: when almost nothing is about the brand, say why and what to do."""
    res = analyze(AnalyzeRequest(brand="Chaiwala Co.", provider="mock", mentions=_mentions()))
    res.mentions = [m.model_copy(update={"about_brand": False}) for m in res.mentions]
    r = compose(res)
    assert r.headline.startswith("None of the 18 mentions")
    assert any("Search words" in e for e in r.errors)


def test_search_words_reach_every_platform(monkeypatch):
    from kahani import sources
    from kahani.sources import apify, news, x_api
    monkeypatch.setenv("X_BEARER_TOKEN", "t")
    monkeypatch.setenv("APIFY_TOKEN", "t")
    got = {}
    monkeypatch.setattr(news, "google_news", lambda b, limit, terms=None: got.setdefault("news", terms) and [])
    monkeypatch.setattr(x_api, "_search", lambda q, tok, limit: got.setdefault("x", q) and [])
    monkeypatch.setattr(apify, "run_actor", lambda actor, inp, tok, limit: got.setdefault("reddit", inp) and [])
    sources.search_brand("boat", ["news", "x", "reddit"], 10, ["boAt earbuds", "boAt Airdopes"])
    assert got["news"] == ["boAt earbuds", "boAt Airdopes"]
    assert got["x"] == '("boAt earbuds" OR "boAt Airdopes") -is:retweet'
    assert got["reddit"]["searches"] == ["boAt earbuds", "boAt Airdopes"]
