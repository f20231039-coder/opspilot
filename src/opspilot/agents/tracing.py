"""Run config for every graph call: thread id, and tenant/user/run ids as trace metadata.

LangGraph passes this metadata to every node's callbacks, so each node's trace span (Langfuse, or
any LangChain callback) carries tenant_id and run_id. The same run_id is written to audit events.
"""

import os
import uuid
from collections.abc import Sequence

from langchain_core.callbacks import BaseCallbackHandler

from opspilot.agents.threads import thread_config
from opspilot.tenancy.context import TenantContext


def run_config(ctx: TenantContext, conversation: str, *, run_id: str | None = None,
               callbacks: Sequence[BaseCallbackHandler] = ()) -> dict:
    """Pass the same run_id when resuming an interrupted run (approval) so its spans join the run."""
    config = thread_config(ctx, conversation)
    run_id = run_id or uuid.uuid4().hex
    config.update(
        run_name="opspilot-run",
        tags=[f"tenant:{ctx.tenant_id}"],
        callbacks=list(callbacks),
        metadata={"tenant_id": ctx.tenant_id, "user_id": ctx.user_id, "role": ctx.role, "run_id": run_id,
                  "conversation": conversation,
                  # Langfuse groups traces by these keys
                  "langfuse_session_id": config["configurable"]["thread_id"], "langfuse_user_id": ctx.user_id,
                  "langfuse_tags": [f"tenant:{ctx.tenant_id}"]},
    )
    return config


def langfuse_callbacks() -> list[BaseCallbackHandler]:
    """A Langfuse handler when its keys are set (read from the environment), else nothing."""
    if not (os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")):
        return []
    from langfuse.langchain import CallbackHandler
    return [CallbackHandler()]
