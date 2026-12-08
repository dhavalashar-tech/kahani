from __future__ import annotations

from abc import ABC, abstractmethod

from ..schema import MentionSentiment


class ProviderError(RuntimeError):
    pass


class Provider(ABC):
    name: str = "base"

    @abstractmethod
    def analyze_batch(
        self, brand: str, brand_context: str | None, mentions: list[dict]
    ) -> list[MentionSentiment]:
        """mentions: [{"id": ..., "text": ..., "source": ...}] -> one result per mention."""
