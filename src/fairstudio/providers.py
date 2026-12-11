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
from pathlib import Path

TAVILY_URL = "https://api.tavily.com"
HTTP_TIMEOUT = 20  # seconds
MAX_PAGE_CHARS = 20_000

# The values an admin can save on the AI settings page. The same names are used in .env.
SETTING_NAMES = ("AI_MODEL_PROVIDER", "AI_MODEL_NAME", "AI_MODEL_BASE_URL", "AI_MODEL_API_KEY",
                 "SEARCH_PROVIDER", "TAVILY_API_KEY")
SECRET_NAMES = ("AI_MODEL_API_KEY", "TAVILY_API_KEY")
MODEL_PROVIDERS = ("openai", "azure-openai", "anthropic", "openrouter", "ollama", "local")
SEARCH_PROVIDERS = ("tavily", "bing", "duckduckgo", "none")
DEFAULT_SETTINGS_FILE = "ai_settings.json"


class ProviderNotConfigured(RuntimeError):
    """A needed setting is missing. The message names the variable to set."""


# ---- where the values come from --------------------------------------------------------------------------------------
def settings_path() -> Path:
    """The file the AI settings page writes. Set AI_SETTINGS_FILE to move it."""
    return Path(os.environ.get("AI_SETTINGS_FILE", DEFAULT_SETTINGS_FILE)).expanduser()


def saved_settings() -> dict:
    """Values an admin saved on the web page. An empty value means "switched off"."""
    try:
        raw = json.loads(settings_path().read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {name: str(raw[name]).strip() for name in SETTING_NAMES
            if isinstance(raw.get(name), str)}


def current_env() -> dict:
    """The settings in force: values saved on the web page come first, then .env (os.environ)."""
    env = dict(os.environ)
    env.update(saved_settings())
    return env


def save_settings(updates: dict) -> dict:
    """Save the admin's values and return the settings now in force. A missing name keeps its current value."""
    now = current_env()
    stored = {name: updates.get(name, now.get(name, "") or "").strip() for name in SETTING_NAMES}
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(stored, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)  # only the account that runs the API can read the keys
    except OSError:
        pass  # Windows does not always allow this
    os.replace(tmp, path)
    return current_env()


@dataclass(frozen=True)
class ModelSettings:
    provider: str = ""
    model: str = ""
    base_url: str = ""
    api_key: str = ""

    @classmethod
    def from_env(cls, env: dict | None = None) -> "ModelSettings":
        env = current_env() if env is None else env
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
            raise ProviderNotConfigured("TAVILY_API_KEY is not set: add it on the AI settings page, or in .env, to turn on web research")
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
    env = current_env() if env is None else env
    name = env.get("SEARCH_PROVIDER", "tavily").strip().lower()
    if name in ("", "none"):
        raise ProviderNotConfigured("SEARCH_PROVIDER is 'none': set it to tavily to turn on web research")
    if name == "tavily":
        return TavilySearchProvider(env.get("TAVILY_API_KEY", "").strip())
    if name == "bing":
        raise ProviderNotConfigured("Bing search: get an API key from Azure and set BING_SEARCH_API_KEY in .env")
    if name == "duckduckgo":
        raise ProviderNotConfigured("DuckDuckGo: no key needed, but the VM cannot reach it right now. Set SEARCH_PROVIDER=none for now.")
    raise ProviderNotConfigured(f"SEARCH_PROVIDER '{name}' is not supported yet: use tavily or none")


def build_model(**options):
    """The configured model client. Raises ProviderNotConfigured when a needed setting is missing.
    Options go to HttpLLM: timeout (seconds per call) and deadline (a time.monotonic() value)."""
    from .agent.llm import HttpLLM

    s = ModelSettings.from_env()
    if not s.ready:
        raise ProviderNotConfigured("the AI model is not set up: set " + ", ".join(s.missing()) + " on the AI settings page or in .env")
    try:
        return HttpLLM(s.provider, s.model, s.base_url, s.api_key, **options)
    except ValueError as e:
        raise ProviderNotConfigured(str(e)) from None


def ai_status(env: dict | None = None) -> dict:
    """What is set up, without any secret. Used by GET /ai/status and the AI settings page."""
    env = current_env() if env is None else env
    model = ModelSettings.from_env(env)
    search_name = env.get("SEARCH_PROVIDER", "tavily").strip().lower()
    search_ready = search_name == "tavily" and bool(env.get("TAVILY_API_KEY", "").strip())
    return {
        "model": model.public(),
        "search": {"provider": search_name, "api_key_set": bool(env.get("TAVILY_API_KEY", "").strip()),
                   "ready": search_ready, "missing": [] if search_ready else ["TAVILY_API_KEY"]},
        "settings_file": str(settings_path()),
        "saved_on_page": bool(saved_settings()),
        "model_providers": list(MODEL_PROVIDERS),
        "search_providers": list(SEARCH_PROVIDERS),
    }
