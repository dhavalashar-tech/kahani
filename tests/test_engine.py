"""Offline tests: they use the mock provider and a stubbed Claude/Gemini, so no keys are needed."""

import csv
from pathlib import Path

from fastapi.testclient import TestClient

import kahani.engine as engine
from api import app
from kahani.providers.base import Provider, ProviderError
from kahani.schema import AnalyzeRequest, Mention, MentionSentiment, Polarity

SAMPLE = Path(__file__).parent.parent / "samples" / "chai_comments.csv"
client = TestClient(app)


def _sample_mentions():
    with open(SAMPLE, encoding="utf-8") as f:
        return [{"id": r["id"], "text": r["text"], "source": r["source"]} for r in csv.DictReader(f)]


def test_api_mock_end_to_end():
    r = client.post("/v1/sentiment/analyze",
                    json={"brand": "Chaiwala Co.", "provider": "mock", "mentions": _sample_mentions()})
    assert r.status_code == 200
    d = r.json()
    assert len(d["mentions"]) == 18 and not d["errors"]
    langs = d["summary"]["languages"]
    assert langs.get("hinglish") and langs.get("hi")
    assert d["summary"]["needs_attention"] >= 1


def test_csv_upload():
    with open(SAMPLE, "rb") as f:
        r = client.post("/v1/sentiment/analyze-csv", data={"brand": "Chaiwala Co.", "provider": "mock"},
                        files={"file": ("c.csv", f, "text/csv")})
    assert r.status_code == 200 and r.json()["summary"]["total"] == 18


def test_rejects_empty_and_unknown_provider():
    assert client.post("/v1/sentiment/analyze", json={"brand": "x", "mentions": []}).status_code == 400
    r = client.post("/v1/sentiment/analyze",
                    json={"brand": "x", "provider": "nope", "mentions": [{"id": "1", "text": "hi"}]})
    assert r.status_code == 200 and r.json()["errors"]


def _fake(pol, score):
    class Fake(Provider):
        def analyze_batch(self, brand, ctx, mentions):
            return [MentionSentiment(id=m["id"], language="en", script="latin", english_gist="x",
                                     about_brand=True, polarity=pol, score=score, confidence=0.9,
                                     is_sarcastic=False, emotions=[], aspects=[],
                                     purchase_intent="none", needs_attention=False, rationale="x")
                    for m in mentions]
    return Fake()


def test_ensemble_merges_and_flags_disagreement(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    fakes = {"claude": _fake(Polarity.positive, 0.8), "gemini": _fake(Polarity.negative, -0.4)}
    monkeypatch.setattr(engine, "get_provider", lambda n: fakes[n])
    res = engine.analyze(AnalyzeRequest(brand="b", provider="ensemble",
                                        mentions=[Mention(id="1", text="t")]))
    m = res.mentions[0]
    assert m.provider == "ensemble" and m.agreement is False
    assert abs(m.score - 0.2) < 1e-6 and m.confidence < 0.9


def test_ensemble_falls_back_when_one_provider_fails(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    def gp(n):
        if n == "gemini":
            raise ProviderError("gemini: set GEMINI_API_KEY")
        return _fake(Polarity.positive, 0.7)
    monkeypatch.setattr(engine, "get_provider", gp)
    res = engine.analyze(AnalyzeRequest(brand="b", provider="ensemble",
                                        mentions=[Mention(id="1", text="t")]))
    assert res.mentions[0].provider == "claude" and res.errors


def test_batching_covers_every_mention(monkeypatch):
    monkeypatch.setattr(engine, "BATCH_SIZE", 3)
    monkeypatch.setattr(engine, "get_provider", lambda n: _fake(Polarity.neutral, 0.0))
    ms = [Mention(id=str(i), text="t") for i in range(10)]
    res = engine.analyze(AnalyzeRequest(brand="b", provider="claude", mentions=ms))
    assert [m.id for m in res.mentions] == [str(i) for i in range(10)]


def test_ensemble_without_gemini_key_uses_claude_only(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    asked = []

    def gp(n):
        asked.append(n)
        return _fake(Polarity.positive, 0.7)
    monkeypatch.setattr(engine, "get_provider", gp)
    res = engine.analyze(AnalyzeRequest(brand="b", provider="ensemble",
                                        mentions=[Mention(id="1", text="t")]))
    assert "gemini" not in asked
    assert res.provider == "claude" and res.mentions[0].provider == "claude"
    assert any("Gemini" in e for e in res.errors)


def test_ensemble_gemini_failing_gives_one_plain_note(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(engine, "BATCH_SIZE", 2)

    class Busy(Provider):
        def analyze_batch(self, brand, ctx, mentions):
            raise ProviderError("gemini: API error 503: busy")
    monkeypatch.setattr(engine, "get_provider", lambda n: Busy() if n == "gemini" else _fake(Polarity.positive, 0.7))
    ms = [Mention(id=str(i), text="t") for i in range(6)]
    res = engine.analyze(AnalyzeRequest(brand="b", provider="ensemble", mentions=ms))
    assert len(res.mentions) == 6 and all(m.provider == "claude" and m.about_brand for m in res.mentions)
    assert len(res.errors) == 1 and "Claude's labels were used" in res.errors[0]


def test_gemini_retries_when_busy(monkeypatch):
    from google.genai import errors as genai_errors

    import kahani.providers.gemini as gem
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(gem.time, "sleep", lambda s: None)
    calls = []

    class Resp:
        text = '{"results": []}'

    class Models:
        def generate_content(self, **kw):
            calls.append(1)
            if len(calls) == 1:
                raise genai_errors.APIError(503, {"error": {"message": "busy", "status": "UNAVAILABLE"}})
            return Resp()
    p = gem.GeminiProvider()
    p.client = type("C", (), {"models": Models()})()
    assert p.analyze_batch("b", None, [{"id": "1", "text": "t"}]) == []
    assert len(calls) == 2
