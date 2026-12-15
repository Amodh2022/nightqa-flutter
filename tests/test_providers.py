from types import SimpleNamespace

import pytest

from nightqa.providers import ProviderError, get_provider
from nightqa.providers.claude import AnthropicProvider
from nightqa.providers.openai_compat import OpenAICompatProvider


def test_rules_is_the_default(monkeypatch):
    monkeypatch.delenv("NIGHTQA_PROVIDER", raising=False)
    assert get_provider() is None


def test_unknown_provider():
    with pytest.raises(ProviderError):
        get_provider("gpt-in-a-box")


class FakeMessages:
    def __init__(self, reply):
        self.reply = reply
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.reply


def _msg(text, stop="end_turn"):
    return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)])


def test_anthropic_provider_sends_system_and_user():
    fake = SimpleNamespace(messages=FakeMessages(_msg('{"ok": true}')))
    p = AnthropicProvider(model="some-model", client=fake)
    assert p.complete("sys", "hi") == '{"ok": true}'
    assert fake.messages.kwargs["system"] == "sys"
    assert fake.messages.kwargs["model"] == "some-model"
    assert fake.messages.kwargs["messages"] == [{"role": "user", "content": "hi"}]


def test_anthropic_refusal_is_an_error():
    fake = SimpleNamespace(messages=FakeMessages(_msg("", stop="refusal")))
    with pytest.raises(ProviderError):
        AnthropicProvider(model="m", client=fake).complete("s", "u")


def test_openai_compat(monkeypatch):
    monkeypatch.setenv("NIGHTQA_BASE_URL", "http://localhost:11434/v1")
    seen = {}

    def post(url, headers, body, timeout):
        seen.update(url=url, headers=headers, body=body)
        return {"choices": [{"message": {"content": "hello"}}]}

    p = OpenAICompatProvider(model="llama3", api_key="k", post=post)
    assert p.complete("s", "u") == "hello"
    assert seen["url"] == "http://localhost:11434/v1/chat/completions"
    assert seen["headers"]["Authorization"] == "Bearer k"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "s"}


def test_openai_compat_needs_a_model(monkeypatch):
    monkeypatch.delenv("NIGHTQA_MODEL", raising=False)
    with pytest.raises(ProviderError):
        OpenAICompatProvider(post=lambda *a: {})
