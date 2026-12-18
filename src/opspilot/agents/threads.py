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


@asynccontextmanager
async def open_checkpointer(path: Path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(path)) as saver:
        yield saver
