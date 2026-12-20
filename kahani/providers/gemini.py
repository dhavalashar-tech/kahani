"""Gemini provider (google-genai SDK, JSON schema output)."""

from __future__ import annotations

import os
import re
import time

from google import genai
from google.genai import errors as genai_errors
from pydantic import ValidationError

from ..prompt import SYSTEM_PROMPT, build_user_message
from ..schema import BatchResult
from .base import Provider, ProviderError


RETRY_CODES = {429, 500, 503}  # busy, or over the per-minute limit: worth waiting a little
MAX_TRIES = int(os.getenv("KAHANI_GEMINI_TRIES", "3"))


def _retry_delay(message: str | None, attempt: int) -> float:
    m = re.search(r"retry in ([\d.]+)s", message or "")
    return min(float(m.group(1)) + 1 if m else 5.0 * (attempt + 1), 30.0)


class GeminiProvider(Provider):
    name = "gemini"
    max_workers = int(os.getenv("KAHANI_GEMINI_WORKERS", "2"))  # the free tier allows 5 requests a minute

    def __init__(self, model: str | None = None):
        if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
            raise ProviderError("gemini: set GEMINI_API_KEY")
        self.client = genai.Client()
        self.model = model or os.getenv("KAHANI_GEMINI_MODEL", "gemini-3.8-flash")

    def analyze_batch(self, brand, brand_context, mentions):
        for attempt in range(MAX_TRIES):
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
                break
            except genai_errors.APIError as e:
                if e.code in RETRY_CODES and attempt + 1 < MAX_TRIES:
                    time.sleep(_retry_delay(e.message, attempt))
                    continue
                raise ProviderError(f"gemini: API error {e.code}: {str(e.message)[:160]}") from e
        try:
            return BatchResult.model_validate_json(response.text or "").results
        except ValidationError as e:
            raise ProviderError("gemini: response did not match the schema") from e
