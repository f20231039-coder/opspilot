"""A free-tier text generator for bulk jobs (synthetic questions, chunk contexts).

Bulk jobs use free models on the Gemini API that are not the answering model, so they do not eat its
daily quota (and eval runs stay on one model). Free models are often overloaded (503), so calls fail
over along a list: a model that stays overloaded is skipped for this call, one whose daily quota is
used up is skipped for the rest of the job. When every model is out for the day, QuotaExhausted lets
the job stop cleanly and resume later.
"""

import time
from collections.abc import Callable

from opspilot.common.llm import QuotaExhausted

# 2026-12-18: gemma-4-31b-it and gemma-4-26b-a4b-it were returning 503 (high demand) for minutes at a time
GENERATORS = ("gemma-4-26b-a4b-it", "gemini-3.1-flash-lite", "gemma-4-31b-it")
RETRIES = 6


def _daily(e: BaseException) -> bool:
    return getattr(e, "code", None) == 429 and "PerDay" in str(e)


def _transient(e: BaseException) -> bool:
    return getattr(e, "code", None) in (429, 500, 503)


def retrying_call(raw: Callable[[str], str], *, errors: tuple[type[BaseException], ...],
                  sleep: Callable[[float], None] = time.sleep) -> Callable[[str], str]:
    """One model: wait out per-minute limits and brief overloads; the daily limit raises QuotaExhausted."""
    return failover_call([("model", raw)], errors=errors, sleep=sleep, tries=RETRIES)


def failover_call(models: list[tuple[str, Callable[[str], str]]], *, errors: tuple[type[BaseException], ...],
                  sleep: Callable[[float], None] = time.sleep, tries: int = 2) -> Callable[[str], str]:
    out_for_day: set[str] = set()

    def call(prompt: str) -> str:
        for rounds in range(3):
            for name, raw in models:
                if name in out_for_day:
                    continue
                for attempt in range(tries):
                    try:
                        return raw(prompt)
                    except errors as e:
                        if _daily(e):
                            out_for_day.add(name)
                            break
                        if not _transient(e):
                            raise
                        if attempt < tries - 1:
                            sleep(20 * (attempt + 1))
            if len(out_for_day) == len(models):
                raise QuotaExhausted("every free generator model is out of quota for today")
            sleep(60 * (rounds + 1))  # all overloaded right now: wait, then go round again
        raise QuotaExhausted("free generator models stayed overloaded; re-run later")
    return call


def free_generator(models: tuple[str, ...] = GENERATORS) -> Callable[[str], str]:  # pragma: no cover - network
    from dotenv import load_dotenv
    from google import genai
    from google.genai import errors

    load_dotenv(".env")
    client = genai.Client()

    def raw_for(model: str) -> Callable[[str], str]:
        return lambda prompt: client.models.generate_content(model=model, contents=prompt).text or ""

    return failover_call([(m, raw_for(m)) for m in models], errors=(errors.APIError,))


def model_generator(model) -> Callable[[str], str]:
    """A LangChain chat model as a generator (e.g. Mistral on Bedrock). Reaching the run's cost cap
    stops the job like a quota stop: what was done is kept and a re-run continues."""
    from opspilot.common.cost import CostCapExceeded

    def call(prompt: str) -> str:
        try:
            reply = model.invoke(prompt)
        except CostCapExceeded as e:
            raise QuotaExhausted(f"run cost cap reached: {e}") from e
        return reply.content if isinstance(reply.content, str) else str(reply.content)
    return call


def paid_generator(cap_usd: float = 0.50) -> Callable[[str], str]:  # pragma: no cover - network
    """The configured fallback model (Mistral Large 3 on Bedrock), capped per run."""
    from opspilot.common.config import get_settings
    from opspilot.common.llm import build_model, start_run

    settings = get_settings()
    start_run(settings, cap_usd=cap_usd)
    return model_generator(build_model(settings.models.fallback, settings))
