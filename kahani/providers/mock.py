"""Offline keyword provider. Not a real model: it exists so the service, UI and
tests run without API keys. Real analysis comes from Claude or Gemini."""

from __future__ import annotations

import re

from ..schema import (
    AspectCategory,
    AspectSentiment,
    Emotion,
    MentionSentiment,
    Polarity,
    PurchaseIntent,
)
from .base import Provider

POS = {
    "good", "great", "love", "awesome", "amazing", "best", "nice", "superb", "excellent",
    "accha", "achha", "badhiya", "mast", "zabardast", "paisa vasool", "shandar", "bahut acha",
    "अच्छा", "बढ़िया", "मस्त", "🔥", "❤️", "😍", "👌", "super", "semma", "romba nalla",
}
NEG = {
    "bad", "worst", "hate", "poor", "fake", "broken", "late", "refund", "cheated", "waste",
    "bekaar", "bekar", "faltu", "bakwas", "ghatiya", "dhoka", "kharab", "mehenga", "zyada",
    "बेकार", "घटिया", "खराब", "धोखा", "🤮", "😡", "🤡", "mosam", "waste of money",
}
ASPECTS = {
    "price": AspectCategory.price_value, "mehenga": AspectCategory.price_value,
    "paisa": AspectCategory.price_value, "taste": AspectCategory.taste_or_experience,
    "swad": AspectCategory.taste_or_experience, "flavour": AspectCategory.taste_or_experience,
    "packaging": AspectCategory.packaging, "packet": AspectCategory.packaging,
    "delivery": AspectCategory.delivery, "customer care": AspectCategory.customer_service,
    "support": AspectCategory.customer_service, "quality": AspectCategory.product_quality,
    "ad": AspectCategory.marketing_or_ad,
}
HINGLISH = re.compile(r"\b(hai|nahi|bahut|accha|achha|yaar|bhai|kya|par|mein|zyada|ekdum)\b", re.I)


class MockProvider(Provider):
    name = "mock"

    def analyze_batch(self, brand, brand_context, mentions):
        out = []
        for m in mentions:
            t = m["text"]
            low = t.lower()
            p = sum(1 for w in POS if w in low)
            n = sum(1 for w in NEG if w in low)
            if p and n:
                pol, score = Polarity.mixed, (p - n) / (p + n) * 0.5
            elif p:
                pol, score = Polarity.positive, min(1.0, 0.4 + 0.2 * p)
            elif n:
                pol, score = Polarity.negative, -min(1.0, 0.4 + 0.2 * n)
            else:
                pol, score = Polarity.neutral, 0.0
            if re.search(r"[ऀ-ॿ]", t):
                lang, script = "hi", "devanagari"
            elif re.search(r"[஀-௿]", t):
                lang, script = "ta", "tamil"
            elif HINGLISH.search(t):
                lang, script = "hinglish", "latin"
            else:
                lang, script = "en", "latin"
            aspects = [
                AspectSentiment(aspect=k, category=c, polarity=pol, evidence=k)
                for k, c in ASPECTS.items()
                if re.search(rf"\b{re.escape(k)}\b", low)
            ][:3]
            emo = [Emotion.joy] if pol == Polarity.positive else (
                [Emotion.frustration] if pol == Polarity.negative else [])
            out.append(MentionSentiment(
                id=m["id"], language=lang, script=script, english_gist=t[:120],
                about_brand=True, polarity=pol, score=round(score, 2), confidence=0.3,
                is_sarcastic=False, emotions=emo, aspects=aspects,
                purchase_intent=PurchaseIntent.none,
                needs_attention=any(w in low for w in ("refund", "cheated", "dhoka", "fake")),
                rationale="keyword match (offline mock, not a model)",
            ))
        return out
