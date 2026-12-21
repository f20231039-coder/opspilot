"""Record real runs for the website's replay mode.

Each ticket runs through the same graph the API serves, and its events are built by the API's own
functions (`_node_event`, `_done`), so a replay shows exactly what a live run shows. A ticket that pauses
for approval is continued twice from the same saved checkpoint, once rejected and once approved by the
tenant's approver, so both branches share one real prefix. The audit log keeps both decisions for that
demo proposal (approve, then reject).

    uv run python -m opspilot.demo.record [--only checkout,attack] [--out web/public/runs]
"""

import argparse
import asyncio
import json
import time
import uuid
from contextlib import AsyncExitStack
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import yaml
from langgraph.types import Command
from pydantic import BaseModel

from opspilot.agents.tracing import run_config
from opspilot.api.runs import _done, _node_event, run_meta
from opspilot.common.llm import start_run

TICKETS_FILE = Path("configs/demo_tickets.yaml")


class DemoTicket(BaseModel):
    id: str
    title: str
    subtitle: str
    tenant: str
    user: str
    ticket: str
    as_of: str | None = None


class _Clock:
    """Run time without the time a person would spend deciding: branches continue from the pause."""

    def __init__(self, offset: float = 0.0) -> None:
        self.offset, self.start = offset, time.monotonic()

    def now(self) -> float:
        return round(self.offset + time.monotonic() - self.start, 2)


class _Spend:
    def __init__(self, cost: float = 0.0, tokens: dict | None = None) -> None:
        self.cost, self.tokens = cost, {k: list(v) for k, v in (tokens or {}).items()}

    def add(self, tracker) -> None:
        self.cost += tracker.spent
        for model, (i, o) in tracker.tokens.items():
            seen = self.tokens.setdefault(model, [0, 0])
            seen[0] += i
            seen[1] += o


async def _drive(graph, graph_input, config, clock: _Clock, spend: _Spend, first_id: int,
                 state_config: dict | None = None) -> list[dict]:
    events: list[dict] = []

    def emit(kind: str, data: dict) -> None:
        events.append({"id": first_id + len(events), "event": kind, "data": data})

    tracker = start_run()
    try:
        async for chunk in graph.astream(graph_input, config, stream_mode="updates"):
            for node, update in chunk.items():
                if node != "__interrupt__":
                    emit("node", _node_event(node, update, clock.now()))
    except Exception as e:  # noqa: BLE001 - a failed run is recorded as it happened
        spend.add(tracker)
        emit("error", {"message": f"{type(e).__name__}: {e}"})
        return events
    spend.add(tracker)
    snapshot = await graph.aget_state(state_config or config)  # the newest point of the thread, not a fork's base
    if snapshot.interrupts:
        emit("interrupt", dict(snapshot.interrupts[0].value))
    else:
        emit("done", _done(snapshot.values, run_meta(clock.now(), spend.cost, spend.tokens)))
    return events


def _approver(rt, tenant: str) -> str:
    return next(u.user_id for u in rt.tenants[tenant].demo_users if u.role == "approver")


async def record_ticket(rt, ticket: DemoTicket) -> dict:
    ctx = rt.context(ticket.user)
    config = run_config(ctx, uuid.uuid4().hex[:12], run_id=uuid.uuid4().hex)
    state: dict = {"question": ticket.ticket, "tenant_ctx": ctx}
    if ticket.as_of:
        state["as_of"] = ticket.as_of
    clock, spend = _Clock(), _Spend()
    events = await _drive(rt.graph, state, config, clock, spend, 1)
    guard = next((e for e in events if e["event"] == "node" and e["data"]["node"] == "input_guard"), None)
    flagged = bool(guard and (guard["data"].get("summary") or "").startswith("Flagged"))
    branches = None
    if events and events[-1]["event"] == "interrupt":
        pause = (await rt.graph.aget_state(config)).config
        thread = {**config, "configurable": {k: v for k, v in pause["configurable"].items() if k != "checkpoint_id"}}
        paused_at, cost, tokens = clock.now(), spend.cost, spend.tokens
        interrupt = events[-1]["data"]
        branches = {}
        # approve first: execute_tool refuses any proposal the audit log already holds a decision for, so a
        # recorded reject would block the approve branch. The reject branch then executes nothing.
        for name, decision in (("approve", {"decision": "approve", "seen_args_hash": interrupt["args_hash"]}),
                               ("reject", {"decision": "reject"})):
            decision["approver_id"] = _approver(rt, ticket.tenant)
            # a fresh copy of the pause for each branch: a resume value is stored on the checkpoint it resumes,
            # so resuming the same checkpoint twice would replay the first decision
            fork = await rt.graph.aupdate_state(pause, None)
            branches[name] = await _drive(rt.graph, Command(resume=decision), {**config, **fork}, _Clock(paused_at),
                                          _Spend(cost, tokens), events[-1]["id"] + 1, thread)
    kind: Literal["answer", "approval", "flagged"] = "flagged" if flagged else "approval" if branches else "answer"
    return {**ticket.model_dump(), "kind": kind, "recorded_at": datetime.now(UTC).date().isoformat(),
            "events": events, "branches": branches}


def load_tickets(path: Path = TICKETS_FILE) -> list[DemoTicket]:
    return [DemoTicket.model_validate(t) for t in yaml.safe_load(path.read_text(encoding="utf-8"))["tickets"]]


async def _main(only: set[str] | None, out: Path) -> None:  # pragma: no cover - opens the real index and models
    from opspilot.agents.runtime import open_runtime
    from opspilot.common.config import get_settings

    settings, tickets = get_settings(), load_tickets()
    out.mkdir(parents=True, exist_ok=True)
    async with AsyncExitStack() as stack:
        runtimes: dict = {}
        for t in tickets:
            if only and t.id not in only:
                continue
            if t.tenant not in runtimes:
                runtimes[t.tenant] = await open_runtime(stack, settings, t.tenant)
            run = await record_ticket(runtimes[t.tenant], t)
            (out / f"{t.id}.json").write_text(json.dumps(run, indent=1, default=str), encoding="utf-8")
            last = (run["branches"] or {}).get("approve") or run["events"]
            print(f"{t.id}: {run['kind']}, {len(run['events'])} events, ends with {last[-1]['event']}")
    index = [{"id": t.id, "title": t.title, "subtitle": t.subtitle, "tenant": t.tenant} for t in tickets
             if (out / f"{t.id}.json").exists()]
    (out / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")


def main(argv: list[str] | None = None) -> None:  # pragma: no cover
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--only", default=None)
    ap.add_argument("--out", type=Path, default=Path("web/public/runs"))
    args = ap.parse_args(argv)
    asyncio.run(_main(set(args.only.split(",")) if args.only else None, args.out))


if __name__ == "__main__":  # pragma: no cover
    main()
