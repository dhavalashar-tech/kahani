"""Paid influencer video detection and the 'how viewers reacted to sponsored content' section.
Offline: YouTube and the LLM are stubbed."""

import kahani.report as report
import kahani.sponsorship as sponsorship
from kahani.engine import analyze
from kahani.report import ReportRequest, build_report, compose
from kahani.report_render import to_html, to_markdown
from kahani.schema import AnalyzeRequest, Mention, PostInfo
from kahani.sources import Fetched, fetch_links, search_brand, yt_api


def _info(**kw):
    base = {"id": "vid00000001", "title": "Dal tadka recipe", "channel": "Cook With Riya",
            "description": "", "tags": [], "views": 120000, "has_paid_label": False}
    return base | kw


# ---------------- detection ----------------


def test_youtube_label_alone_means_paid():
    p = sponsorship.classify(_info(has_paid_label=True), "Tata Sampann")
    assert p.paid == "paid" and "YouTube 'includes paid promotion' label" in p.signals


def test_disclosure_words():
    cases = {
        "Loved this dal #ad": "paid",
        "This video is sponsored by Tata Sampann": "paid",
        "In association with @TataSampann": "paid",
        "#PaidPartnership with the brand": "paid",
        "यह वीडियो प्रायोजित है": "paid",
        "Use code RIYA10 for 10% off": "likely_paid",
        "Ingredients list, links: amzn.to/abc": "likely_paid",
        "My #adidas shoes and #address change": "organic",  # '#ad' must be a whole tag
        "Grandma's dal recipe, no shortcuts": "organic",
    }
    for desc, want in cases.items():
        assert sponsorship.classify(_info(description=desc)).paid == want, desc


def test_features_brand_ignores_spacing_and_case():
    p = sponsorship.classify(_info(description="made with tatasampann toor dal"), "Tata Sampann")
    assert p.features_brand
    assert not sponsorship.classify(_info(), "Tata Sampann").features_brand


def test_fetch_videos_info_reads_paid_label(monkeypatch):
    calls = []

    def fake_get(session, path, params):
        calls.append(params)
        return {"items": [
            {"id": "a" * 11, "snippet": {"title": "A", "channelTitle": "C", "tags": ["dal"]},
             "statistics": {"viewCount": "5"}, "paidProductPlacementDetails": {"hasPaidProductPlacement": True}},
            {"id": "b" * 11, "snippet": {"title": "B"}, "statistics": {}},
        ]}

    monkeypatch.setattr(yt_api, "_get", fake_get)
    got = yt_api.fetch_videos_info(["a" * 11, "b" * 11, "a" * 11], "k")
    assert "paidProductPlacementDetails" in calls[0]["part"] and calls[0]["id"].count(",") == 1
    assert got["a" * 11]["has_paid_label"] and got["a" * 11]["tags"] == ["dal"]
    assert got["b" * 11]["has_paid_label"] is False


def _stub_youtube(monkeypatch, infos):
    monkeypatch.setenv("YOUTUBE_API_KEY", "k")
    monkeypatch.setattr(yt_api, "search_videos", lambda q, key, max_videos: [{"id": i} for i in infos])
    monkeypatch.setattr(yt_api, "fetch_videos_info", lambda ids, key: {i: infos[i] for i in ids if i in infos})
    monkeypatch.setattr(yt_api, "fetch_comments", lambda vid, key, max_comments, include_replies=True: [
        yt_api.Comment(id=f"{vid}-c{n}", author="u", text=f"comment {n} on {vid}", likes=0, reply_count=0,
                       published_at="") for n in range(2)])


def test_search_attaches_video_to_each_comment(monkeypatch):
    _stub_youtube(monkeypatch, {"p" * 11: _info(id="p" * 11, description="#ad Tata Sampann dal"),
                                "o" * 11: _info(id="o" * 11)})
    r = search_brand("Tata Sampann", ["youtube"], 10)
    paid = [m for m in r.mentions if m.post and m.post.paid == "paid"]
    assert len(paid) == 2 and paid[0].post.features_brand
    assert any("1 of 2 videos look like paid promotions" in n for n in r.notes)


def test_links_still_work_if_video_check_fails(monkeypatch):
    _stub_youtube(monkeypatch, {})

    def boom(ids, key):
        raise RuntimeError("quota")

    monkeypatch.setattr(yt_api, "fetch_videos_info", boom)
    r = fetch_links(["https://youtu.be/" + "z" * 11], 5)
    assert len(r.mentions) == 2 and r.mentions[0].post is None
    assert any("could not check videos" in n for n in r.notes)


# ---------------- report section ----------------


def _post(vid, paid="organic", **kw):
    return PostInfo(id=vid, url=f"https://www.youtube.com/watch?v={vid}", title=f"Video {vid}", channel="Riya",
                    views=50000, paid=paid, signals=["#ad"] if paid != "organic" else [], **kw)


def _campaign_mentions():
    paid, unpaid = _post("PAID", "paid", features_brand=True), _post("FREE")
    texts_paid = ["Dal taste is great, ordering now", "Paid review, bekaar ad", "Riya didi love your kitchen",
                  "Is the price worth it?"]
    texts_free = ["Taste good", "price mehenga hai", "bakwas packaging"]
    ms = [Mention(id=f"p{i}", text=t, source="youtube", post=paid) for i, t in enumerate(texts_paid)]
    ms += [Mention(id=f"f{i}", text=t, source="youtube", post=unpaid) for i, t in enumerate(texts_free)]
    ms += [Mention(id="n1", text="Good dal brand", source="news")]
    return ms


def test_report_compares_paid_and_unpaid(monkeypatch):
    monkeypatch.setattr(report, "search_brand", lambda b, p, n, t=None: Fetched(mentions=_campaign_mentions()))
    r = build_report(ReportRequest(brand="Tata Sampann", provider="mock"))
    sp = r.sponsored
    assert sp and sp.videos_checked == 2 and len(sp.posts) == 1 and sp.posts[0].comments == 4
    assert sp.sponsored.comments == 4 and sp.compare.label == "Unpaid videos" and sp.compare.comments == 3
    assert sp.takeaway and sp.themes  # built from counts with the mock provider
    html, md = to_html(r), to_markdown(r)
    assert "How viewers reacted to sponsored content" in html and "Video PAID" in html
    assert "## How viewers reacted to sponsored content" in md and "| Paid videos | Unpaid videos |" in md


def test_no_paid_videos_says_so(monkeypatch):
    ms = [m.model_copy(update={"post": _post("FREE")}) for m in _campaign_mentions()]
    monkeypatch.setattr(report, "search_brand", lambda b, p, n, t=None: Fetched(mentions=ms))
    r = build_report(ReportRequest(brand="Tata Sampann", provider="mock"))
    assert r.sponsored and not r.sponsored.posts and r.sponsored.sponsored is None
    assert "none look like paid promotions" in to_html(r)


def test_no_videos_no_section(monkeypatch):
    monkeypatch.setattr(report, "search_brand",
                        lambda b, p, n, t=None: Fetched(mentions=[Mention(id="a", text="good", source="news")]))
    r = build_report(ReportRequest(brand="X", provider="mock"))
    assert r.sponsored is None and "sponsored content" not in to_html(r)


def _labelled(provider="claude"):
    res = analyze(AnalyzeRequest(brand="Tata Sampann", provider="mock", mentions=_campaign_mentions()))
    res.provider = provider  # pretend a real model labelled them, so the model steps run
    return res


def test_model_moves_other_brand_sponsorship_out(monkeypatch):
    def fake_ask(brand, posts, provider):
        return sponsorship._Verdicts(videos=[
            sponsorship._VideoVerdict(id=p.id, paid_promotion=p.id == "PAID", sponsor="Aashirvaad",
                                      for_brand=False, reason="sponsored by Aashirvaad") for p in posts])

    monkeypatch.setattr(sponsorship, "ask_model", fake_ask)
    monkeypatch.setattr(report, "write_narrative", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("off")))
    r = compose(_labelled())
    assert not r.sponsored.posts and r.sponsored.other_brand_posts[0].sponsor == "Aashirvaad"
    assert "paid for by other brands (Aashirvaad)" in to_html(r)


def test_model_can_flag_unlabelled_video(monkeypatch):
    ms = _campaign_mentions()
    for m in ms:
        if m.post and m.post.id == "FREE":
            m.post = m.post.model_copy(update={"description": "Tata Sampann toor dal recipe"})

    def fake_ask(brand, posts, provider):
        assert [p.id for p in posts] == ["PAID", "FREE"]  # FREE is sent because it names the brand
        return sponsorship._Verdicts(videos=[sponsorship._VideoVerdict(
            id=p.id, paid_promotion=True, sponsor="Tata Sampann", for_brand=True, reason="brand partner") for p in posts])

    monkeypatch.setattr(sponsorship, "ask_model", fake_ask)
    monkeypatch.setattr(report, "write_narrative", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("off")))
    res = analyze(AnalyzeRequest(brand="Tata Sampann", provider="mock", mentions=ms))
    res.provider = "claude"
    r = compose(res)
    assert {p.paid for p in r.sponsored.posts} == {"paid", "likely_paid"}
    assert r.sponsored.compare.label == "Everything else"


def test_model_check_failure_keeps_keyword_result(monkeypatch):
    def boom(*a):
        raise RuntimeError("no key")

    monkeypatch.setattr(sponsorship, "ask_model", boom)
    monkeypatch.setattr(report, "write_narrative", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("off")))
    r = compose(_labelled())
    assert len(r.sponsored.posts) == 1
    assert any("Sponsor check by model failed" in e for e in r.errors)


def test_writeup_marks_paid_comments_and_keeps_creator_talk():
    res = _labelled()
    sp, items, _ = report.sponsored_reaction("Tata Sampann", res.mentions, "mock")
    items[2] = items[2].model_copy(update={"about_brand": False})  # "Riya didi love your kitchen"
    paid_ids = report._paid_ids(items, sp)
    picked = report._pick_for_writeup(items, paid_ids)
    assert picked[0].id in paid_ids and "p2" in {m.id for m in picked}
    text = report._writeup_input("Tata Sampann", None, res.summary, picked, sp)
    assert "[p0] youtube [paid video]" in text and "[not about the brand]" in text
    assert "Comments under paid videos for the brand: 4" in text


def test_labeller_sees_what_the_comment_is_under(monkeypatch):
    seen = {}

    class Spy:
        def analyze_batch(self, brand, ctx, batch):
            seen["batch"] = batch
            return []

    monkeypatch.setattr("kahani.engine.get_provider", lambda name: Spy())
    analyze(AnalyzeRequest(brand="T", provider="claude", mentions=_campaign_mentions()[:1]))
    assert seen["batch"][0]["under"] == "youtube post by Riya: Video PAID [paid promotion]"
