"""Gemini provider (google-genai SDK, JSON schema output)."""

from __future__ import annotations

import os

from google import genai
from google.genai import errors as genai_errors
from pydantic import ValidationError

from ..prompt import SYSTEM_PROMPT, build_user_message
from ..schema import BatchResult
from .base import Provider, ProviderError


class GeminiProvider(Provider):
    name = "gemini"

    def __init__(self, model: str | None = None):
        if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
            raise ProviderError("gemini: set GEMINI_API_KEY")
        self.client = genai.Client()
        self.model = model or os.getenv("KAHANI_GEMINI_MODEL", "gemini-3.8-flash")

    def analyze_batch(self, brand, brand_context, mentions):
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=build_user_message(brand, brand_context, mentions),
                config={
                    "system_instruction": SYSTEM_PROMPT,
                    "response_mime_type": "application/json",
                    "response_json_schema": BatchResult.model_json_schema(),
                },
            )
        except genai_errors.APIError as e:
            raise ProviderError(f"gemini: API error {e.code}: {e.message}") from e
        try:
            return BatchResult.model_validate_json(response.text or "").results
        except ValidationError as e:
            raise ProviderError("gemini: response did not match the schema") from e
