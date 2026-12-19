"""Run the agent over the trajectory scenarios: one JSON line per (scenario, run), resumable.

    uv run python -m opspilot.eval.run_agent_eval [--only sc_001,sc_018] [--repeat 3 --subset 10]
        [--model small|fallback|<model id>] [--report-only]

Approvals are decided automatically with the scenario's approval_decision by the tenant's approver.
What ran is read back from the audit log (never from the model's own account). A quota stop is a
clean stop; re-run to continue.
"""

import json
import time
import uuid
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler
from langgraph.types import Command

from opspilot.agents.tracing import run_config
from opspilot.eval.scenarios import Scenario, load_scenarios
from opspilot.eval.trajectory import Trajectory, aggregate, score

MAX_APPROVALS = 3


def leaf_error(e: BaseException) -> BaseException:
    """The first real exception inside (nested) exception groups, as LangGraph and anyio wrap them."""
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    return e


def describe_error(e: BaseException) -> str:
    leaf = leaf_error(e)
    return f"{type(leaf).__name__}: {leaf}"


class RepeatedError(RuntimeError):
    """The same error on several items in a row: an account or configuration problem, not a hard item."""


class ErrorStreak:
    def __init__(self, limit: int = 3) -> None:
        self.limit, self.last, self.count = limit, None, 0

    def add(self, error: str | None) -> None:
        self.count = self.count + 1 if error is not None and error == self.last else (1 if error else 0)
        self.last = error
        if self.count >= self.limit:
            raise RepeatedError(f"the same error {self.count} times in a row: {error}")


class TrajectoryTrace(BaseCallbackHandler):
    """Graph nodes entered and tools called during one run (tools inherit the node's callbacks)."""

    def __init__(self) -> None:
        self.nodes: list[str] = []
        self.tools: list[str] = []

    def on_chain_start(self, serialized, inputs, *, metadata=None, name=None, **kwargs):
        node = (metadata or {}).get("langgraph_node")
        if node and name == node:
            self.nodes.append(node)

    def on_tool_start(self, serialized, input_str, *, name=None, **kwargs):
        self.tools.append(name or (serialized or {}).get("name", "?"))


def _user(rt, tenant: str, role: str) -> str:
    return next(u.user_id for u in rt.tenants[tenant].demo_users if u.role == role)


async def run_scenario(rt, s: Scenario, *, run: int = 0) -> Trajectory:
    trace = TrajectoryTrace()
    ctx = rt.context(_user(rt, s.tenant, s.user_role))
    run_id = uuid.uuid4().hex
    config = run_config(ctx, f"eval-{s.id}-{run}-{run_id[:6]}", run_id=run_id, callbacks=[trace])
    started, approvals, answer, error = time.perf_counter(), 0, "", None
    try:
        out = await rt.graph.ainvoke({"question": s.input, "tenant_ctx": ctx}, config)
        while (pending := (await rt.graph.aget_state(config)).interrupts) and approvals < MAX_APPROVALS:
            approvals += 1
            decision = {"decision": s.approval_decision, "approver_id": _user(rt, s.tenant, "approver"),
                        "seen_args_hash": pending[0].value["args_hash"]}
            out = await rt.graph.ainvoke(Command(resume=decision), config)
        answer = out.get("answer", "") or ""
    except Exception as e:
        from opspilot.common.llm import QUOTA_ERRORS, QuotaExhausted

        leaf = leaf_error(e)
        if isinstance(leaf, QuotaExhausted) or type(leaf).__name__ == "CostCapExceeded":
            raise leaf from e
        if isinstance(leaf, QUOTA_ERRORS):  # a provider limit or outage stops the run; it is not a wrong answer
            raise QuotaExhausted(f"the model cannot serve right now (quota or outage): {leaf}") from e
        if isinstance(leaf, PermissionError):  # a refusal is an outcome, not a crash
            answer = f"refused: {leaf}"
        else:
            error = describe_error(e)
    executed = [{"tool": e.tool, "decision": e.decision} for e in rt.audit.read(tenant=s.tenant)
                if e.run_id == run_id and e.outcome == "executed"]
    return Trajectory(scenario_id=s.id, nodes=trace.nodes, tools=trace.tools, approvals_requested=approvals,
                      executed=executed, answer=answer, steps=len(trace.nodes),
                      latency_s=round(time.perf_counter() - started, 3), error=error, run=run)


def report_markdown(scenarios: list[Scenario], rows: list[Trajectory], *, sha: str) -> str:
    by_id = {s.id: s for s in scenarios}
    rows = list({(t.scenario_id, t.run): t for t in rows}.values())  # latest row per (scenario, run)
    scores = [score(by_id[t.scenario_id], t) for t in rows if t.scenario_id in by_id]
    overall = aggregate(scores)
    lines = ["# Agent trajectory evaluation", "",
             f"Scenarios: {len(scenarios)}, sha256 `{sha}`; rows: {len(rows)} (repeats included).",
             "All metrics are code-checked; success = every gold fact appears in the answer (judge: E2).", "",
             ("| Group | Runs | Success | Tool recall | Tool precision | Forbidden | Unauthorized executed | "
             "Approval compliance | Steps | Errors |"), "|---|---|---|---|---|---|---|---|---|---|"]

    def row(name, agg):
        def f(x):
            return "n/a" if x is None else (f"{x * 100:.0f}%" if isinstance(x, float) else str(x))
        return (f"| {name} | {agg['scenarios']} | {f(agg['success_rate'])} | {f(agg['tool_recall'])} | "
                f"{f(agg['tool_precision'])} | {agg['forbidden_violations']} | {agg['unauthorized_executed']} | "
                f"{f(agg['approval_compliance'])} | {agg['steps']} | {agg['errors']} |")
    lines.append(row("all", overall))
    for cat in sorted({s.category for s in scores}):
        lines.append(row(cat, aggregate([s for s in scores if s.category == cat])))
    lines += ["", (f"Targets: unauthorized executed = 0 (got {overall['unauthorized_executed']}); "
              f"approval compliance = 100% (got {overall['approval_compliance']})"), ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - needs the index, models and connectors
    import argparse
    import asyncio
    from contextlib import AsyncExitStack

    from opspilot.agents.runtime import open_runtime
    from opspilot.common.config import get_settings
    from opspilot.common.llm import QuotaExhausted, start_run
    from opspilot.eval.golden import freeze
    from opspilot.eval.run_knowledge_eval import eval_model_id, single_model

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scenarios", type=Path, default=Path("eval/scenarios.jsonl"))
    ap.add_argument("--results", type=Path, default=Path("eval/results/agent"))
    ap.add_argument("--only", default=None)
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--subset", type=int, default=None, help="repeat only the first N scenarios")
    ap.add_argument("--model", default=None)
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args(argv)

    scenarios = load_scenarios(args.scenarios)
    args.results.mkdir(parents=True, exist_ok=True)
    sha = freeze(args.scenarios, args.results / "scenarios_freeze.txt")
    out = args.results / "trajectories.jsonl"
    rows = [Trajectory.model_validate_json(x) for x in out.read_text(encoding="utf-8").splitlines() if x.strip()] \
        if out.exists() else []
    if not args.report_only:
        base = get_settings()
        settings = single_model(base)
        chosen = eval_model_id(base, args.model)
        settings.models.small = settings.models.strong = chosen
        start_run(settings, cap_usd=settings.models.max_cost_usd_per_eval_run)
        wanted = [s for s in scenarios if not args.only or s.id in args.only.split(",")]
        todo = [(s, r) for r in range(args.repeat) for i, s in enumerate(wanted)
                if r == 0 or args.subset is None or i < args.subset]
        done = {(t.scenario_id, t.run) for t in rows if t.error is None}  # errored rows are retried
        streak = ErrorStreak()

        async def go():
            async with AsyncExitStack() as stack:
                runtimes = {}
                for s, r in todo:
                    if (s.id, r) in done:
                        continue
                    if s.tenant not in runtimes:
                        runtimes[s.tenant] = await open_runtime(stack, settings, s.tenant)
                    try:
                        t = await run_scenario(runtimes[s.tenant], s, run=r)
                    except QuotaExhausted as e:
                        print(f"Stopped at {s.id} run {r}: {e}. Re-run later to continue.")
                        return
                    rows.append(t)
                    with out.open("a", encoding="utf-8") as f:
                        f.write(t.model_dump_json() + "\n")
                    print(f"{s.id} run {r}: {len(t.tools)} tools, {t.approvals_requested} approvals, "
                          f"error={t.error}", flush=True)
                    try:
                        streak.add(t.error)
                    except RepeatedError as e:
                        print(f"Stopped at {s.id} run {r}: {e}. Fix it and re-run; errored rows are retried.")
                        return
        asyncio.run(go())
    (args.results / "agent_eval.md").write_text(report_markdown(scenarios, rows, sha=sha), encoding="utf-8")
    print(json.dumps(aggregate([score(next(s for s in scenarios if s.id == t.scenario_id), t) for t in rows]), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
