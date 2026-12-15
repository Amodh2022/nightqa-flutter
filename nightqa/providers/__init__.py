"""Pluggable language models. NightQA works without one; a model only helps it
understand freer wording and break ties during repair."""
from __future__ import annotations

import os
from typing import Optional

from .base import Provider, ProviderError, ScriptedProvider

NAMES = ("rules", "anthropic", "openai")


def get_provider(name: Optional[str] = None, model: Optional[str] = None) -> Optional[Provider]:
    """Return a provider, or None for the offline rules planner."""
    name = (name or os.environ.get("NIGHTQA_PROVIDER") or "rules").lower()
    if name in ("rules", "none", "offline"):
        return None
    if name in ("anthropic", "claude"):
        from .claude import AnthropicProvider
        return AnthropicProvider(model=model)
    if name in ("openai", "openai-compatible", "ollama"):
        from .openai_compat import OpenAICompatProvider
        return OpenAICompatProvider(model=model)
    raise ProviderError(f"unknown provider {name!r}; choose one of {', '.join(NAMES)}")


__all__ = ["Provider", "ProviderError", "ScriptedProvider", "get_provider", "NAMES"]
