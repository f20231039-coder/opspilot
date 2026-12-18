"""Runs in the background, one asyncio task per run, with an append-only event log per run.

Events are numbered from 1. A run's stream pauses at an approval interrupt; deciding the approval
resumes the same LangGraph thread (same config, same run_id) and appends more events.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from langgraph.types import Command

from opspilot.agents.threads import check_thread_owner
from opspilot.agents.tracing import langfuse_callbacks, run_config
from opspilot.tenancy.context import TenantContext

SPECIALISTS = ("knowledge", "data", "action")
Status = Literal["running", "interrupted", "done", "error"]


@dataclass
class RunRecord:
    run_id: str
    tenant: str
    user_id: str
    config: dict
    status: Status = "running"
    events: list[dict] = field(default_factory=list)
    interrupt: dict | None = None
    changed: asyncio.Event = field(default_factory=asyncio.Event)

    def emit(self, kind: str, data: dict) -> None:
        self.events.append({"id": len(self.events) + 1, "event": kind, "data": data})
        self.changed.set()
        self.changed = asyncio.Event()

    @property
    def paused_or_over(self) -> bool:
        return self.status in ("interrupted", "done", "error")


def _node_event(node: str, update: Any) -> dict:
    data: dict = {"node": node, "keys": sorted(update) if isinstance(update, dict) else []}
    if node in SPECIALISTS:
        data["tool"] = node
        finding = (update or {}).get("findings", {}).get(node) if isinstance(update, dict) else None
        if isinstance(finding, dict):
            data["ok"] = finding.get("error") is None
        proposed = (update or {}).get("proposed_actions") if isinstance(update, dict) else None
        if node == "action" and proposed:
            data["proposed"] = proposed[-1].get("tool") if isinstance(proposed[-1], dict) else None
    return data


def _done(values: dict) -> dict:
    return {"answer": values.get("answer", ""), "citations": values.get("citations", []),
            "grounded": values.get("grounded"), "notes": values.get("notes", []),
            "abstain_reason": values.get("abstain_reason")}


class RunManager:
    def __init__(self, runtime_for: Callable[[str], Awaitable[Any]]) -> None:
        self.runtime_for = runtime_for
        self.runs: dict[str, RunRecord] = {}
        self._tasks: set[asyncio.Task] = set()

    async def start(self, ctx: TenantContext, ticket: str, as_of: str | None = None) -> RunRecord:
        run_id = uuid.uuid4().hex
        config = run_config(ctx, uuid.uuid4().hex[:12], run_id=run_id, callbacks=langfuse_callbacks())
        rec = RunRecord(run_id=run_id, tenant=ctx.tenant_id, user_id=ctx.user_id, config=config)
        self.runs[run_id] = rec
        state = {"question": ticket, "tenant_ctx": ctx}
        if as_of:
            state["as_of"] = as_of
        self._spawn(self._drive(rec, state))
        return rec

    async def resume(self, rec: RunRecord, decision: dict) -> None:
        rec.status, rec.interrupt = "running", None
        self._spawn(self._drive(rec, Command(resume=decision)))

    def _spawn(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _drive(self, rec: RunRecord, graph_input) -> None:
        try:
            rt = await self.runtime_for(rec.tenant)
            if isinstance(graph_input, dict):  # new input (not an approval decision): owner only
                await check_thread_owner(rt.graph, rec.config, graph_input["tenant_ctx"])
            async for chunk in rt.graph.astream(graph_input, rec.config, stream_mode="updates"):
                for node, update in chunk.items():
                    if node != "__interrupt__":
                        rec.emit("node", _node_event(node, update))
            snapshot = await rt.graph.aget_state(rec.config)
            if snapshot.interrupts:
                rec.interrupt = snapshot.interrupts[0].value
                rec.status = "interrupted"
                rec.emit("interrupt", {"run_id": rec.run_id, **rec.interrupt})
            else:
                rec.status = "done"
                rec.emit("done", _done(snapshot.values))
        except Exception as e:  # noqa: BLE001 - any failure ends the run with an error event
            rec.status = "error"
            rec.emit("error", {"message": f"{type(e).__name__}: {e}"})

    def pending(self, tenant: str) -> list[RunRecord]:
        return [r for r in self.runs.values() if r.tenant == tenant and r.status == "interrupted" and r.interrupt]

    def by_proposal(self, tenant: str, proposal_id: str) -> RunRecord | None:
        return next((r for r in self.pending(tenant) if r.interrupt["proposal"]["id"] == proposal_id), None)

    async def aclose(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
