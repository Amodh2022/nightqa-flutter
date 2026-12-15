"""Claude through the official `anthropic` SDK (pip install "nightqa[anthropic]")."""
from __future__ import annotations

import os
from typing import Optional

from .base import ProviderError

DEFAULT_MODEL = "claude-sonnet-5-5"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: Optional[str] = None, api_key: Optional[str] = None,
                 max_tokens: int = 8000, client=None):
        self.model = model or os.environ.get("NIGHTQA_MODEL") or DEFAULT_MODEL
        self.max_tokens = max_tokens
        if client is None:
            try:
                import anthropic
            except ImportError as e:
                raise ProviderError(
                    'the anthropic provider needs the SDK: pip install "nightqa[anthropic]"') from e
            key = api_key or os.environ.get("NIGHTQA_API_KEY")
            # With no key given, the SDK finds ANTHROPIC_API_KEY or an `ant auth login` profile.
            client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        self.client = client

    def complete(self, system: str, user: str) -> str:
        try:
            msg = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
        except Exception as e:  # the SDK raises many types; NightQA reports them the same way
            raise ProviderError(f"Claude request failed: {e}") from e
        if getattr(msg, "stop_reason", None) == "refusal":
            raise ProviderError("Claude declined this request")
        text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
        if not text.strip():
            raise ProviderError("Claude returned no text")
        return text
