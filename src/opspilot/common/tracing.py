"""Run config for LangChain/LangGraph calls: tenant/run metadata plus Langfuse tracing.

Langfuse is used only when LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set, so tests
and offline runs need no account. Keys are read from the environment (load .env first).
"""

import os
from typing import Any


def tracing_enabled() -> bool:
    return bool(os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"))


def make_handler() -> Any:
    from langfuse.langchain import CallbackHandler

    return CallbackHandler()


def trace_config(*, tenant_id: str, run_id: str, user_id: str,
                 callbacks: list[Any] | None = None) -> dict[str, Any]:
    """RunnableConfig for one run; every node and tool call inherits it."""
    handlers = list(callbacks or [])
    if tracing_enabled():
        handlers.append(make_handler())
    return {
        "callbacks": handlers,
        "tags": [tenant_id],
        "metadata": {
            "tenant_id": tenant_id,
            "run_id": run_id,
            "user_id": user_id,
            # Langfuse maps these onto the trace's user, session and tags.
            "langfuse_user_id": user_id,
            "langfuse_session_id": run_id,
            "langfuse_tags": [tenant_id],
        },
    }
