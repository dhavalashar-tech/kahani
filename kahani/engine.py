"""Runs mentions through a provider in batches and builds the brand summary."""

from __future__ import annotations

import os
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from .providers import ProviderError, get_provider
from .schema import (
    AnalyzeRequest,
    AnalyzeResponse,
    AspectSummary,
    BrandSummary,
    MentionSentiment,
    Polarity,
    ScoredMention,
)

BATCH_SIZE = int(os.getenv("KAHANI_BATCH_SIZE", "20"))
MAX_WORKERS = int(os.getenv("KAHANI_MAX_WORKERS", "4"))


def _chunks(items, n):
    for i in range(0, len(items), n):
        yield items[i : i + n]


def _run_provider(name, brand, ctx, payload) -> tuple[dict[str, MentionSentiment], list[str]]:
    """Returns results keyed by mention id, plus errors. Never raises for one bad batch."""
    errors: list[str] = []
    try:
        provider = get_provider(name)
    except ProviderError as e:
        return {}, [str(e)]

    def work(batch):
        try:
            return provider.analyze_batch(brand, ctx, batch), None
        except ProviderError as e:
            return [], f"{e} (batch starting {batch[0]['id']})"

    results: dict[str, MentionSentiment] = {}
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, getattr(provider, "max_workers", MAX_WORKERS))) as pool:
        for res, err in pool.map(work, list(_chunks(payload, BATCH_SIZE))):
            if err:
                errors.append(err)
            for r in res:
                results[r.id] = r
    missing = [m["id"] for m in payload if m["id"] not in results]
    if missing and not errors:
        errors.append(f"{name}: no result for {len(missing)} mention(s): {missing[:5]}")
    return results, errors


def _second_opinion_note(errs, got, name, other=None, other_got=None, payload=None) -> list[str]:
    """One plain line instead of an error per batch when the other model covered the gap."""
    if not errs or other is None or not payload:
        return errs
    missing = [m["id"] for m in payload if m["id"] not in got]
    if not missing or not all(mid in other_got for mid in missing):
        return errs
    first = errs[0].split(" (batch starting")[0]
    return [f"{name} could not label {len(missing)} of {len(payload)} mentions (it was busy or over its "
            f"limit), so {other}'s labels were used for those. First error: {first[:160]}"]


def _merge_ensemble(a: MentionSentiment, b: MentionSentiment) -> tuple[MentionSentiment, bool]:
    """Claude's labels lead; Gemini acts as a second opinion."""
    agree = a.polarity == b.polarity
    merged = a.model_copy(
        update={
            "score": round((a.score + b.score) / 2, 3),
            "confidence": round(min(a.confidence, b.confidence) * (1.0 if agree else 0.6), 3),
            "needs_attention": a.needs_attention or b.needs_attention,
            "is_sarcastic": a.is_sarcastic or b.is_sarcastic,
        }
    )
    return merged, agree


def _post_hint(p) -> str:
    """Tells the labeller what the comment sits under, so creator talk isn't scored as brand talk."""
    paid = {"paid": " [paid promotion]", "likely_paid": " [possibly a paid promotion]"}.get(p.paid, "")
    return f"{p.platform} post by {p.channel or 'unknown'}: {p.title[:120]}{paid}"


def analyze(req: AnalyzeRequest) -> AnalyzeResponse:
    provider = (req.provider or os.getenv("KAHANI_PROVIDER", "claude")).lower()
    payload = [
        {"id": m.id, "text": m.text, **({"source": m.source} if m.source else {}),
         **({"under": _post_hint(m.post)} if m.post else {})}
        for m in req.mentions
    ]
    by_id = {m.id: m for m in req.mentions}
    errors: list[str] = []
    scored: list[ScoredMention] = []

    if provider == "ensemble" and not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
        provider = "claude"
        errors.append("No Gemini key is set (GEMINI_API_KEY), so only Claude was used.")

    if provider == "ensemble":
        with ThreadPoolExecutor(max_workers=2) as pool:
            fc = pool.submit(_run_provider, "claude", req.brand, req.brand_context, payload)
            fg = pool.submit(_run_provider, "gemini", req.brand, req.brand_context, payload)
            (rc, ec), (rg, eg) = fc.result(), fg.result()
        errors += _second_opinion_note(ec, rc, "Claude") + _second_opinion_note(eg, rg, "Gemini", "Claude", rc, payload)
        for mid, m in by_id.items():
            a, b = rc.get(mid), rg.get(mid)
            if a and b:
                r, agree = _merge_ensemble(a, b)
                used = "ensemble"
            elif a or b:
                r, agree, used = (a or b), None, ("claude" if a else "gemini")
            else:
                continue
            scored.append(ScoredMention(**r.model_dump(), provider=used, text=m.text,
                                        source=m.source, author=m.author, url=m.url, post=m.post,
                                        agreement=agree))
    else:
        results, errs = _run_provider(provider, req.brand, req.brand_context, payload)
        errors += errs
        for mid, m in by_id.items():
            if mid in results:
                scored.append(ScoredMention(**results[mid].model_dump(), provider=provider,
                                            text=m.text, source=m.source, author=m.author, url=m.url,
                                            post=m.post))

    return AnalyzeResponse(
        brand=req.brand,
        provider=provider,
        mentions=scored,
        summary=summarize(req.brand, scored),
        errors=errors,
    )


def summarize(brand: str, items: list[ScoredMention]) -> BrandSummary:
    relevant = [m for m in items if m.about_brand]
    pol = Counter(m.polarity for m in relevant)
    n = len(relevant) or 1

    aspects: dict[str, dict] = defaultdict(lambda: {"mentions": 0, "positive": 0, "negative": 0})
    for m in relevant:
        seen = set()
        for a in m.aspects:
            key = (a.aspect.strip().lower(), a.category)
            if key in seen:
                continue
            seen.add(key)
            s = aspects[key]
            s["mentions"] += 1
            s["positive"] += a.polarity == Polarity.positive
            s["negative"] += a.polarity == Polarity.negative
    summaries = [
        AspectSummary(aspect=k[0], category=k[1], net=round((v["positive"] - v["negative"]) / v["mentions"], 2), **v)
        for k, v in aspects.items()
    ]

    return BrandSummary(
        brand=brand,
        total=len(items),
        about_brand=len(relevant),
        positive=pol[Polarity.positive],
        negative=pol[Polarity.negative],
        neutral=pol[Polarity.neutral],
        mixed=pol[Polarity.mixed],
        net_sentiment=round((pol[Polarity.positive] - pol[Polarity.negative]) / n, 3),
        avg_score=round(sum(m.score for m in relevant) / n, 3),
        sarcastic=sum(m.is_sarcastic for m in relevant),
        needs_attention=sum(m.needs_attention for m in relevant),
        emotions=dict(Counter(e.value for m in relevant for e in m.emotions).most_common()),
        languages=dict(Counter(m.language for m in items).most_common()),
        sources=dict(Counter(m.source or "unknown" for m in items).most_common()),
        purchase_intent=dict(Counter(m.purchase_intent.value for m in relevant).most_common()),
        top_praised=sorted([s for s in summaries if s.positive], key=lambda s: (-s.positive, s.net * -1))[:5],
        top_complaints=sorted([s for s in summaries if s.negative], key=lambda s: (-s.negative, s.net))[:5],
    )
