"""Runs in the background, one asyncio task per run, with an append-only event log per run.

Events are numbered from 1. A run's stream pauses at an approval interrupt; deciding the approval
resumes the same LangGraph thread (same config, same run_id) and appends more events.
"""

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from langgraph.types import Command

from opspilot.agents.threads import check_thread_owner
from opspilot.agents.tracing import langfuse_callbacks, run_config
from opspilot.api.summaries import step_summary
from opspilot.common.llm import start_run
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
    started: float = field(default_factory=time.monotonic)
    paused_at: float | None = None  # when the run stopped for a person; that wait is not run time
    cost_usd: float = 0.0
    tokens: dict[str, list[int]] = field(default_factory=dict)  # model -> [input, output], over every drive

    def elapsed(self) -> float:
        return round(time.monotonic() - self.started, 2)

    def pause_clock(self) -> None:
        self.paused_at = time.monotonic()

    def resume_clock(self) -> None:
        if self.paused_at is not None:
            self.started += time.monotonic() - self.paused_at
            self.paused_at = None

    def add_spend(self, tracker) -> None:
        self.cost_usd += tracker.spent
        for model, (i, o) in tracker.tokens.items():
            seen = self.tokens.setdefault(model, [0, 0])
            seen[0] += i
            seen[1] += o

    def emit(self, kind: str, data: dict) -> None:
        self.events.append({"id": len(self.events) + 1, "event": kind, "data": data})
        self.changed.set()
        self.changed = asyncio.Event()

    @property
    def paused_or_over(self) -> bool:
        return self.status in ("interrupted", "done", "error")


def _node_event(node: str, update: Any, t: float = 0.0) -> dict:
    data: dict = {"node": node, "keys": sorted(update) if isinstance(update, dict) else [],
                  "t": float(t), "summary": step_summary(node, update)}
    if node in SPECIALISTS:
        data["tool"] = node
        finding = (update or {}).get("findings", {}).get(node) if isinstance(update, dict) else None
        if isinstance(finding, dict):
            data["ok"] = finding.get("error") is None
        proposed = (update or {}).get("proposed_actions") if isinstance(update, dict) else None
        if node == "action" and proposed:
            data["proposed"] = proposed[-1].get("tool") if isinstance(proposed[-1], dict) else None
    return data


def run_meta(elapsed_s: float, cost_usd: float, tokens: dict[str, list[int]]) -> dict:
    """Time, model(s), tokens and cost of a whole run (every drive, approval resumes included)."""
    return {"elapsed_s": round(elapsed_s, 2), "model": ", ".join(sorted(tokens)) or "cached",
            "tokens": {"input": sum(t[0] for t in tokens.values()), "output": sum(t[1] for t in tokens.values())},
            "cost_usd": round(cost_usd, 6)}


def _done(values: dict, meta: dict | None = None) -> dict:
    return {"answer": values.get("answer", ""), "citations": values.get("citations", []),
            "grounded": values.get("grounded"), "notes": values.get("notes", []),
            "abstain_reason": values.get("abstain_reason"), **(meta or {})}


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
        rec.resume_clock()
        self._spawn(self._drive(rec, Command(resume=decision)))

    def _spawn(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _drive(self, rec: RunRecord, graph_input) -> None:
        tracker = start_run()  # this task's own cost tracker: the per-run cap applies per run, not per process
        try:
            rt = await self.runtime_for(rec.tenant)
            if isinstance(graph_input, dict):  # new input (not an approval decision): owner only
                await check_thread_owner(rt.graph, rec.config, graph_input["tenant_ctx"])
            async for chunk in rt.graph.astream(graph_input, rec.config, stream_mode="updates"):
                for node, update in chunk.items():
                    if node != "__interrupt__":
                        rec.emit("node", _node_event(node, update, rec.elapsed()))
            rec.add_spend(tracker)
            tracker = None
            snapshot = await rt.graph.aget_state(rec.config)
            if snapshot.interrupts:
                rec.interrupt = snapshot.interrupts[0].value
                rec.status = "interrupted"
                rec.pause_clock()
                rec.emit("interrupt", {"run_id": rec.run_id, **rec.interrupt})
            else:
                rec.status = "done"
                rec.emit("done", _done(snapshot.values, run_meta(rec.elapsed(), rec.cost_usd, rec.tokens)))
        except Exception as e:  # noqa: BLE001 - any failure ends the run with an error event
            if tracker is not None:
                rec.add_spend(tracker)
            rec.status = "error"
            rec.emit("error", {"message": f"{type(e).__name__}: {e}"})

    def pending(self, tenant: str) -> list[RunRecord]:
        return [r for r in self.runs.values() if r.tenant == tenant and r.status == "interrupted" and r.interrupt]

    async def recover(self, tenants: list[str]) -> int:
        """Rebuild runs paused at an approval from the checkpoints on disk (after an API restart).
        Only threads keyed to the tenant are read; the owner comes from the saved state."""
        found = 0
        known = {r.config.get("configurable", {}).get("thread_id") for r in self.runs.values()}
        for tenant in tenants:
            rt = await self.runtime_for(tenant)
            saver = rt.graph.checkpointer
            if saver is None:
                continue
            threads: list[str] = []
            async for checkpoint in saver.alist(None):  # collect first: reading state inside the cursor deadlocks
                thread = checkpoint.config["configurable"]["thread_id"]
                if thread not in threads and thread not in known and thread.startswith(f"{tenant}:"):
                    threads.append(thread)
            for thread in threads:
                config = {"configurable": {"thread_id": thread}}
                snapshot = await rt.graph.aget_state(config)
                values = snapshot.values or {}
                if not snapshot.interrupts or values.get("tenant_id") != tenant:
                    continue
                rec = RunRecord(run_id=values.get("run_id") or uuid.uuid4().hex, tenant=tenant,
                                user_id=values["user_id"], config=config)
                rec.status, rec.interrupt = "interrupted", snapshot.interrupts[0].value
                rec.pause_clock()
                rec.emit("interrupt", {"run_id": rec.run_id, "recovered": True, **rec.interrupt})
                self.runs[rec.run_id] = rec
                found += 1
        return found

    def by_proposal(self, tenant: str, proposal_id: str) -> RunRecord | None:
        return next((r for r in self.pending(tenant) if r.interrupt["proposal"]["id"] == proposal_id), None)

    async def aclose(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
