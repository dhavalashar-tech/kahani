"""Claude provider (Anthropic Messages API, structured outputs)."""

from __future__ import annotations

import os

import anthropic

from ..prompt import SYSTEM_PROMPT, build_user_message
from ..schema import BatchResult
from .base import Provider, ProviderError


class ClaudeProvider(Provider):
    name = "claude"

    def __init__(self, model: str | None = None, effort: str | None = None):
        # Zero-arg client: reads ANTHROPIC_API_KEY, or an `ant auth login` profile.
        self.client = anthropic.Anthropic()
        self.model = model or os.getenv("KAHANI_CLAUDE_MODEL", "claude-opus-5-5")
        # Labelling is a light task: low effort keeps cost and latency down.
        self.effort = effort or os.getenv("KAHANI_CLAUDE_EFFORT", "low")

    def analyze_batch(self, brand, brand_context, mentions):
        try:
            response = self.client.beta.messages.parse(
                model=self.model,
                max_tokens=16000,
                # If a safety classifier declines, the API retries on a fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": self.effort},
                system=SYSTEM_PROMPT,
                messages=[
                    {"role": "user", "content": build_user_message(brand, brand_context, mentions)}
                ],
                output_format=BatchResult,
            )
        except anthropic.AuthenticationError as e:
            raise ProviderError("claude: no valid credentials (set ANTHROPIC_API_KEY)") from e
        except anthropic.RateLimitError as e:
            raise ProviderError("claude: rate limited, try again shortly") from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"claude: API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderError("claude: could not reach the API") from e

        if response.stop_reason == "refusal":
            raise ProviderError("claude: request declined by safety classifier")
        if response.stop_reason == "max_tokens":
            raise ProviderError("claude: output cut off, send a smaller batch")
        if response.parsed_output is None:
            raise ProviderError("claude: response did not match the schema")
        return response.parsed_output.results
