"""Durable conversation threads (LangGraph checkpointer on SQLite).

A thread id is always built from the signed-in tenant and user plus a conversation id, never taken
from user input, so one tenant cannot name another's thread; the input guard also refuses a saved
state that belongs to someone else.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from opspilot.tenancy.context import TenantContext


def thread_config(ctx: TenantContext, conversation: str) -> dict:
    return {"configurable": {"thread_id": f"{ctx.tenant_id}:{ctx.user_id}:{conversation}"}}


async def check_thread_owner(graph, config: dict, ctx: TenantContext) -> None:
    """Refuse new input from anyone but the thread's owner.

    The input guard inside the graph does not cover a thread paused at an approval: LangGraph hands the
    saved interrupt (with the proposal) straight back without running any node. So every caller that
    sends new input to a thread checks here first. (Resuming with an approval decision is not new input.)
    """
    thread = config["configurable"]["thread_id"]
    if not thread.startswith(f"{ctx.tenant_id}:{ctx.user_id}:"):
        raise PermissionError("this conversation belongs to another tenant or user")
    values = (await graph.aget_state(config)).values
    if values and (values.get("tenant_id"), values.get("user_id")) not in ((None, None), (ctx.tenant_id, ctx.user_id)):
        raise PermissionError("this conversation belongs to another tenant or user")


@asynccontextmanager
async def open_checkpointer(path: Path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(path)) as saver:
        yield saver
