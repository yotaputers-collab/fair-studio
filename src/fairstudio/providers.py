"""Model and search provider settings, read from the environment (.env).

Nothing is connected by default. The settings below let an operator choose the parts without changing code:

    AI_MODEL_PROVIDER / AI_MODEL_NAME / AI_MODEL_BASE_URL / AI_MODEL_API_KEY   the model
    SEARCH_PROVIDER / TAVILY_API_KEY                                          the web search for citations

A missing setting gives one clear error message, so the cause is visible in the API log.
Secrets are never returned by ai_status() or written to a log.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

TAVILY_URL = "https://api.tavily.com"
HTTP_TIMEOUT = 20  # seconds
MAX_PAGE_CHARS = 20_000


class ProviderNotConfigured(RuntimeError):
    """A needed setting is missing. The message names the variable to set."""


@dataclass(frozen=True)
class ModelSettings:
    provider: str = ""
    model: str = ""
    base_url: str = ""
    api_key: str = ""

    @classmethod
    def from_env(cls, env: dict | None = None) -> "ModelSettings":
        env = os.environ if env is None else env
        return cls(
            provider=env.get("AI_MODEL_PROVIDER", "").strip().lower(),
            model=env.get("AI_MODEL_NAME", "").strip(),
            base_url=env.get("AI_MODEL_BASE_URL", "").strip(),
            api_key=env.get("AI_MODEL_API_KEY", "").strip(),
        )

    @property
    def ready(self) -> bool:
        return bool(self.provider and self.model) and not self.missing()

    def missing(self) -> list[str]:
        gaps = []
        if not self.provider:
            gaps.append("AI_MODEL_PROVIDER")
        if not self.model:
            gaps.append("AI_MODEL_NAME")
        if not self.api_key and self.provider not in ("ollama", "local"):
            gaps.append("AI_MODEL_API_KEY")
        return gaps

    def public(self) -> dict:
        return {"provider": self.provider, "model": self.model, "base_url": self.base_url,
                "api_key_set": bool(self.api_key), "ready": self.ready, "missing": self.missing()}


class TavilySearchProvider:
    """Web search and page reading for the research tools. Needs TAVILY_API_KEY."""

    def __init__(self, api_key: str, base_url: str = TAVILY_URL, timeout: int = HTTP_TIMEOUT) -> None:
        if not api_key:
            raise ProviderNotConfigured("TAVILY_API_KEY is not set: add it to .env to turn on web research")
        self._key = api_key
        self._base = base_url.rstrip("/")
        self._timeout = timeout

    def _post(self, path: str, body: dict) -> dict:
        data = json.dumps(body).encode()
        req = urllib.request.Request(
            f"{self._base}{path}", data=data, method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Tavily refused the request ({e.code}); check TAVILY_API_KEY and your plan") from None
        except urllib.error.URLError as e:
            raise RuntimeError(f"cannot reach Tavily: {e.reason}") from None

    def search(self, query: str) -> list[dict]:
        """Return [{'title', 'url', 'snippet'}]."""
        out = self._post("/search", {"query": query, "max_results": 8, "search_depth": "basic"})
        return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", "")}
                for r in out.get("results", []) if r.get("url")]

    def fetch(self, url: str) -> str:
        """Return the readable text of one page, with the markup removed."""
        if urllib.parse.urlparse(url).scheme not in ("http", "https"):
            raise ValueError("only http and https links can be read")
        try:
            out = self._post("/extract", {"urls": [url]})
            results = out.get("results") or []
            if results:
                return (results[0].get("raw_content") or "")[:MAX_PAGE_CHARS]
        except RuntimeError:
            pass  # fall back to a direct read below
        req = urllib.request.Request(url, headers={"User-Agent": "FAIR-Studio/1.0 (research)"})
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                html = r.read().decode("utf-8", "replace")
        except (urllib.error.HTTPError, urllib.error.URLError) as e:
            raise RuntimeError(f"cannot read {url}: {e}") from None
        return _html_to_text(html)[:MAX_PAGE_CHARS]


def _html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    return re.sub(r"[ \t\r\f\v]+", " ", html).strip()


def build_search_provider(env: dict | None = None):
    """The configured search provider. Raises ProviderNotConfigured when it is not set up."""
    env = os.environ if env is None else env
    name = env.get("SEARCH_PROVIDER", "tavily").strip().lower()
    if name in ("", "none"):
        raise ProviderNotConfigured("SEARCH_PROVIDER is 'none': set it to tavily to turn on web research")
    if name == "tavily":
        return TavilySearchProvider(env.get("TAVILY_API_KEY", "").strip())
    raise ProviderNotConfigured(f"SEARCH_PROVIDER '{name}' is not supported yet: use tavily")


def build_model():
    """The configured model client. Not written yet, so this always gives a clear error."""
    s = ModelSettings.from_env()
    if not s.ready:
        raise ProviderNotConfigured("the AI model is not set up: set " + ", ".join(s.missing()) + " in .env")
    raise ProviderNotConfigured(
        f"model provider '{s.provider}' is set in .env, but no client for it is written yet"
    )


def ai_status(env: dict | None = None) -> dict:
    """What is set up, without any secret. Used by GET /ai/status."""
    env = os.environ if env is None else env
    model = ModelSettings.from_env(env)
    search_name = env.get("SEARCH_PROVIDER", "tavily").strip().lower()
    search_ready = search_name == "tavily" and bool(env.get("TAVILY_API_KEY", "").strip())
    return {
        "model": model.public(),
        "search": {"provider": search_name, "api_key_set": bool(env.get("TAVILY_API_KEY", "").strip()),
                   "ready": search_ready, "missing": [] if search_ready else ["TAVILY_API_KEY"]},
    }
