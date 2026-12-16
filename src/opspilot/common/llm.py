"""Provider-agnostic chat models by role, with quota fallback, rate limits and caching.

Roles: "small" (triage, grading, routing), "strong" (synthesis, planning), "judge"
(evaluation; a different model family). Model ids are LangChain `init_chat_model`
strings such as "google_genai:<id>" or "bedrock_converse:<id>".
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from langchain_core.globals import set_llm_cache
from langchain_core.language_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_core.runnables import Runnable

from opspilot.common.config import Settings, get_settings

Role = Literal["small", "strong", "judge"]
ROLES: tuple[str, ...] = ("small", "strong", "judge")


class ModelNotConfigured(RuntimeError):
    """A role has no model id in settings."""


class QuotaExhausted(RuntimeError):
    """The primary model hit its quota/rate limit and no fallback could serve."""


def _quota_errors() -> tuple[type[BaseException], ...]:
    """Errors that mean "this provider cannot serve now": fall back instead of failing.

    Gemini (google-genai) raises APIError subclasses for 429 RESOURCE_EXHAUSTED and for
    outages; Bedrock raises botocore ClientError (ThrottlingException etc.).
    """
    found: list[type[BaseException]] = []
    try:
        from google.genai.errors import APIError

        found.append(APIError)
    except ImportError:  # pragma: no cover - provider package optional
        pass
    try:
        from botocore.exceptions import ClientError

        found.append(ClientError)
    except ImportError:  # pragma: no cover
        pass
    return tuple(found)


QUOTA_ERRORS: tuple[type[BaseException], ...] = _quota_errors()

_limiters: dict[str, InMemoryRateLimiter] = {}


def rate_limiter_for(model_id: str, settings: Settings) -> InMemoryRateLimiter | None:
    """One shared limiter per model id, so every role using a model respects its RPM."""
    rpm = settings.models.requests_per_minute.get(model_id)
    if not rpm:
        return None
    if model_id not in _limiters:
        _limiters[model_id] = InMemoryRateLimiter(
            requests_per_second=rpm / 60, check_every_n_seconds=0.1, max_bucket_size=1)
    return _limiters[model_id]


def build_model(model_id: str, settings: Settings) -> BaseChatModel:
    """Instantiate one provider model (patched in tests; never called offline)."""
    from langchain.chat_models import init_chat_model

    return init_chat_model(model_id, temperature=0, timeout=settings.models.timeout_s,
                           max_retries=settings.models.max_retries,
                           rate_limiter=rate_limiter_for(model_id, settings))


def get_chat_model(role: str, *, settings: Settings | None = None) -> BaseChatModel | Runnable:
    """The model for a role; wrapped with the fallback model when one is configured.

    The returned object supports `invoke`, `bind_tools` and `with_structured_output`
    (LangChain applies those to the primary and the fallback alike).
    """
    if role not in ROLES:
        raise ValueError(f"unknown role {role!r}; expected one of {ROLES}")
    settings = settings or get_settings()
    model_id = getattr(settings.models, role)
    if not model_id:
        raise ModelNotConfigured(f"no model configured for role {role!r} (settings.models.{role})")
    primary = build_model(model_id, settings)
    if role == "judge" or not settings.models.fallback:
        return primary
    fallback = build_model(settings.models.fallback, settings)
    return primary.with_fallbacks([fallback], exceptions_to_handle=QUOTA_ERRORS)


@contextmanager
def quota_guard(model_id: str) -> Iterator[None]:
    """Turn provider quota/outage errors into QuotaExhausted, with a clear message."""
    try:
        yield
    except QUOTA_ERRORS as exc:
        raise QuotaExhausted(f"{model_id} cannot serve right now (quota or outage): {exc}") from exc


def enable_llm_cache(path: Path) -> None:
    """Cache identical LLM calls in SQLite (saves free-tier quota on re-runs)."""
    from langchain_community.cache import SQLiteCache

    path.parent.mkdir(parents=True, exist_ok=True)
    set_llm_cache(SQLiteCache(database_path=str(path)))


def disable_llm_cache() -> None:
    set_llm_cache(None)
