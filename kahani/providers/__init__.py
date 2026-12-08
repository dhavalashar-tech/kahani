from __future__ import annotations

from .base import Provider, ProviderError


def get_provider(name: str) -> Provider:
    name = name.lower()
    if name == "claude":
        from .claude import ClaudeProvider

        return ClaudeProvider()
    if name == "gemini":
        from .gemini import GeminiProvider

        return GeminiProvider()
    if name == "mock":
        from .mock import MockProvider

        return MockProvider()
    raise ProviderError(f"unknown provider '{name}' (use claude, gemini, ensemble or mock)")


__all__ = ["Provider", "ProviderError", "get_provider"]
