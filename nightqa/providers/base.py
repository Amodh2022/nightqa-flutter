"""What NightQA needs from a language model: text in, text out."""
from __future__ import annotations

from typing import Protocol


class ProviderError(RuntimeError):
    pass


class Provider(Protocol):
    name: str

    def complete(self, system: str, user: str) -> str:
        """Return the model's reply to one system prompt and one user message."""
        ...


class ScriptedProvider:
    """Returns canned replies in order. Used by the tests and for dry runs."""

    name = "scripted"

    def __init__(self, replies: list[str]):
        self.replies = list(replies)
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        if not self.replies:
            raise ProviderError("no scripted replies left")
        return self.replies.pop(0)
