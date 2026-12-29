"""
Live intent extraction through the Anthropic Messages API.

Opt-in only.  The key comes from a hidden prompt or ANTHROPIC_API_KEY
when live mode starts, passed explicitly to the SDK (which then ignores other
credential sources) and never logged, echoed or sent to the browser.  The
base URL is pinned so an environment override cannot redirect the key.

The model returns JSON constrained by output_schema().  validate_extraction
then applies the authoritative checks.  Every provider failure becomes an
ExtractionError so the service leaves the conversation unchanged.
"""

import dataclasses
import json
import os
from typing import Any

import anthropic

from src.extraction import (
    SYSTEM_PROMPT,
    ExtractionContext,
    ExtractionError,
    ExtractionResult,
    output_schema,
    render_user_content,
    validate_extraction,
    validate_live_search,
)

DEFAULT_MODEL = "claude-haiku-5-5"
API_BASE_URL = "https://api.anthropic.com"


class ConfigurationError(Exception):
    """Live mode cannot start.  The message never contains a credential."""


class AnthropicExtractor:

    mode = "live"

    def __init__(
        self,
        client: "anthropic.Anthropic",
        *,
        model: str = DEFAULT_MODEL,
        effort: str = "low",
        max_tokens: int = 4096,
    ) -> None:
        self._client = client
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.label = f"Live · Anthropic {model}"

    def __repr__(self) -> str:
        return f"AnthropicExtractor(model={self.model!r}, effort={self.effort!r})"

    @property
    def base_url(self) -> Any:
        return self._client.base_url

    def answer_engine(self, model: str):
        from src.answers import AnswerEngine
        return AnswerEngine(self._client.with_options(max_retries=0, timeout=20), model)

    @classmethod
    def from_api_key(
        cls,
        api_key: str,
        *,
        model: str = DEFAULT_MODEL,
        timeout: float = 20.0,
        max_retries: int = 2,
        http_client: Any = None,
    ) -> "AnthropicExtractor":
        client = anthropic.Anthropic(
            api_key=api_key,
            base_url=API_BASE_URL,
            timeout=timeout,
            max_retries=max_retries,
            http_client=http_client,
        )
        return cls(client, model=model)

    @classmethod
    def from_environment(cls, *, model: str = DEFAULT_MODEL, **kwargs: Any) -> "AnthropicExtractor":
        api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if not api_key:
            raise ConfigurationError(
                "Live mode requires ANTHROPIC_API_KEY in the server environment.  "
                "No other credential source is used and there is no offline fallback."
            )
        return cls.from_api_key(api_key, model=model, **kwargs)

    def extract(self, message: str, context: ExtractionContext) -> ExtractionResult:
        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=SYSTEM_PROMPT + (
                    "\nFor any specific support question, extract search_terms even when no "
                    "topic id fits. Copy distinctive feature names first, one word per item, "
                    "then relevant actions. Keep technical acronyms. Never include "
                    "people, companies, domains, secrets, error codes or customer data. "
                    "A short version reply has no search_terms. For an unlisted OpenText product, "
                    "set product_mention to unlisted, leave product_name null and copy the "
                    "explicit product into search_product, including for a product-only reply. "
                    "An unlisted product still needs search_terms for a specific question."
                    if context.live_search else ""),
                messages=[{"role": "user", "content": render_user_content(message, context)}],
                output_config={
                    "effort": self.effort,
                    "format": {"type": "json_schema", "schema": output_schema(
                        context.product_names, context.topic_ids, live_search=context.live_search)},
                },
            )
        # Most specific first: APITimeoutError subclasses APIConnectionError.
        except anthropic.APITimeoutError:
            raise ExtractionError("timeout", "provider request timed out") from None
        except anthropic.APIConnectionError:
            raise ExtractionError("connection", "could not reach the provider") from None
        except anthropic.RateLimitError:
            raise ExtractionError("rate_limited", "provider rate limit") from None
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
            raise ExtractionError("authentication", "provider rejected the credential") from None
        except anthropic.APIStatusError as error:
            raise ExtractionError("provider_error", f"status {error.status_code}") from None

        if response.stop_reason == "refusal":
            raise ExtractionError("refusal", "model declined the request")
        if response.stop_reason == "max_tokens":
            raise ExtractionError("truncated", "output reached max_tokens")
        if response.stop_reason != "end_turn":
            raise ExtractionError("invalid_output", f"unexpected stop_reason {response.stop_reason}")

        text = next((block.text for block in response.content if block.type == "text"), None)
        if text is None:
            raise ExtractionError("invalid_output", "no text block")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            raise ExtractionError("invalid_output", "output is not JSON") from None

        result = (validate_live_search(data, message, context) if context.live_search
                  else validate_extraction(data, context.product_names, context.topic_ids))
        usage = getattr(response, "usage", None)
        return dataclasses.replace(
            result,
            model=getattr(response, "model", self.model),
            usage={
                "input_tokens": getattr(usage, "input_tokens", None),
                "output_tokens": getattr(usage, "output_tokens", None),
            } if usage is not None else None,
        )
