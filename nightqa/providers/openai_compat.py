"""Any OpenAI-compatible chat completions endpoint: OpenAI, a gateway, or a local
server such as Ollama or LM Studio. Uses only the standard library."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Callable, Optional

from .base import ProviderError

Post = Callable[[str, dict, dict, int], dict]


def _post(url: str, headers: dict, body: dict, timeout: int) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={**headers, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise ProviderError(f"{url} answered {e.code}: {detail}") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise ProviderError(f"could not reach {url}: {e}") from e


class OpenAICompatProvider:
    name = "openai"

    def __init__(self, model: Optional[str] = None, api_key: Optional[str] = None,
                 base_url: Optional[str] = None, timeout: int = 120, post: Optional[Post] = None):
        self.model = model or os.environ.get("NIGHTQA_MODEL")
        if not self.model:
            raise ProviderError("set NIGHTQA_MODEL (or --model) to the model your endpoint serves")
        self.base_url = (base_url or os.environ.get("NIGHTQA_BASE_URL")
                         or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key or os.environ.get("NIGHTQA_API_KEY") or os.environ.get("OPENAI_API_KEY")
        self.timeout = timeout
        self.post = post or _post

    def complete(self, system: str, user: str) -> str:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        body = {"model": self.model, "temperature": 0,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}]}
        data = self.post(f"{self.base_url}/chat/completions", headers, body, self.timeout)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(f"unexpected response shape: {str(data)[:200]}") from e
