"""Data contracts for Kahani's sentiment capability.

Everything the LLM returns is validated against these models, so the rest of
the product (dashboards, alerts, campaign planning) can rely on the shape.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Polarity(str, Enum):
    positive = "positive"
    negative = "negative"
    neutral = "neutral"
    mixed = "mixed"


class Emotion(str, Enum):
    joy = "joy"
    trust = "trust"
    excitement = "excitement"
    surprise = "surprise"
    anticipation = "anticipation"
    anger = "anger"
    frustration = "frustration"
    disappointment = "disappointment"
    disgust = "disgust"
    fear = "fear"
    sadness = "sadness"
    confusion = "confusion"


class AspectCategory(str, Enum):
    product_quality = "product_quality"
    taste_or_experience = "taste_or_experience"
    price_value = "price_value"
    packaging = "packaging"
    delivery = "delivery"
    customer_service = "customer_service"
    availability = "availability"
    brand_trust = "brand_trust"
    marketing_or_ad = "marketing_or_ad"
    influencer_or_sponsorship = "influencer_or_sponsorship"
    health_or_safety = "health_or_safety"
    competitor_comparison = "competitor_comparison"
    other = "other"


class PurchaseIntent(str, Enum):
    will_buy = "will_buy"
    already_bought = "already_bought"
    considering = "considering"
    will_not_buy = "will_not_buy"
    stopped_buying = "stopped_buying"
    none = "none"


# ---------- input ----------


class PostInfo(BaseModel):
    """The video or post a comment sits under, and whether it looks like a paid promotion."""

    id: str
    platform: str = "youtube"
    url: Optional[str] = None
    title: str = ""
    channel: str = ""
    views: int = 0
    description: str = Field("", description="Start of the description, used to check for paid promotion")
    paid: str = Field("organic", description="paid | likely_paid | organic")
    signals: list[str] = Field([], description="Why it was flagged: YouTube label, #ad, 'paid partnership'...")
    sponsor: Optional[str] = Field(None, description="Who paid for it, when known")
    for_brand: Optional[bool] = Field(None, description="Is the promotion for the brand being reported on")
    features_brand: bool = Field(False, description="Brand named in the title, description or tags")


class Mention(BaseModel):
    """One piece of brand-related text: a YouTube comment, tweet, review..."""

    id: str = Field(..., description="Caller's id for this mention")
    text: str
    source: Optional[str] = Field(None, description="e.g. youtube, instagram, twitter, review")
    author: Optional[str] = None
    url: Optional[str] = None
    published_at: Optional[str] = None
    post: Optional[PostInfo] = Field(None, description="The video/post this comment is under, if known")


class AnalyzeRequest(BaseModel):
    brand: str = Field(..., description="Brand the mentions are about")
    brand_context: Optional[str] = Field(
        None, description="Optional: category, products, competitors, campaign"
    )
    mentions: list[Mention]
    provider: Optional[str] = Field(
        None, description="claude | gemini | ensemble | mock (default from env)"
    )


# ---------- LLM output (per mention) ----------


class AspectSentiment(BaseModel):
    aspect: str = Field(..., description="Short name in English, e.g. 'price', 'masala flavour'")
    category: AspectCategory
    polarity: Polarity
    evidence: str = Field(..., description="Exact words from the mention that show this")


class MentionSentiment(BaseModel):
    id: str
    language: str = Field(..., description="ISO-ish code: en, hi, hinglish, ta, te, bn, mr, ...")
    script: str = Field(..., description="latin, devanagari, tamil, bengali, ... or mixed")
    english_gist: str = Field(..., description="One line English meaning of the mention")
    about_brand: bool = Field(..., description="False if the mention isn't really about the brand")
    polarity: Polarity
    score: float = Field(..., description="-1.0 (very negative) to 1.0 (very positive)")
    confidence: float = Field(..., description="0.0 to 1.0")
    is_sarcastic: bool
    emotions: list[Emotion]
    aspects: list[AspectSentiment]
    purchase_intent: PurchaseIntent
    needs_attention: bool = Field(
        ..., description="True for complaints, safety issues, or viral-risk negativity"
    )
    rationale: str = Field(..., description="One short sentence on why")


class BatchResult(BaseModel):
    results: list[MentionSentiment]


# ---------- API output ----------


class ScoredMention(MentionSentiment):
    provider: str
    text: str
    source: Optional[str] = None
    author: Optional[str] = None
    url: Optional[str] = None
    post: Optional[PostInfo] = None
    agreement: Optional[bool] = Field(
        None, description="Ensemble only: did Claude and Gemini agree on polarity"
    )


class AspectSummary(BaseModel):
    aspect: str
    category: AspectCategory
    mentions: int
    positive: int
    negative: int
    net: float


class BrandSummary(BaseModel):
    brand: str
    total: int
    about_brand: int
    positive: int
    negative: int
    neutral: int
    mixed: int
    net_sentiment: float = Field(..., description="(pos - neg) / about_brand, -1..1")
    avg_score: float
    sarcastic: int
    needs_attention: int
    emotions: dict[str, int]
    languages: dict[str, int]
    sources: dict[str, int]
    purchase_intent: dict[str, int]
    top_praised: list[AspectSummary]
    top_complaints: list[AspectSummary]


class AnalyzeResponse(BaseModel):
    brand: str
    provider: str
    mentions: list[ScoredMention]
    summary: BrandSummary
    errors: list[str] = []
