"""One end-to-end run: ticket -> triage -> specialists -> proposal -> human approval -> action -> answer.

    uv run python scripts/demo_run.py --tenant tenant_a --ticket "Payments are failing with 5xx ..."
        [--user orbit-operator] [--as-of 2018-10-15] [--approver orbit-approver]
        [--decision ask|approve|reject] [--connectors mock|real]

Tools must be pinned first (scripts/pin_tools.py). Traces go to Langfuse when its keys are set.
"""

import argparse
import asyncio
import json
import time
import uuid
from contextlib import AsyncExitStack

from langgraph.types import Command

from opspilot.agents.runtime import open_runtime
from opspilot.agents.tracing import langfuse_callbacks, run_config
from opspilot.common.config import get_settings
from opspilot.common.llm import start_run


def _first_user(rt, role: str) -> str:
    return next(u.user_id for u in rt.tenants[rt.tenant].demo_users if u.role == role)


def _decide(proposal: dict, payload: dict, approver: str, decision: str) -> dict:
    print("\n--- approval needed ---")
    print(f"tool:      {proposal['tool']}\nreason:    {proposal['reason']}\nevidence:  {proposal['evidence_refs']}")
    print(f"args:      {json.dumps(proposal['args'], indent=2)}\nargs hash: {payload['args_hash'][:16]}...")
    if decision == "ask":
        decision = {"a": "approve", "r": "reject"}.get(input(f"[{approver}] approve or reject? [a/r] ").strip().lower()[:1], "reject")
    return {"decision": decision, "approver_id": approver, "seen_args_hash": payload["args_hash"]}


async def run(a) -> None:
    settings = get_settings()
    if a.connectors:
        settings.connectors.mode = a.connectors
    tracker = start_run(settings)
    started = time.perf_counter()
    async with AsyncExitStack() as stack:
        rt = await open_runtime(stack, settings, a.tenant)
        if not rt.registry.visible_tools(rt.context(_first_user(rt, "admin")), "knowledge"):
            raise SystemExit("no pinned tools: run scripts/pin_tools.py first")
        ctx = rt.context(a.user or _first_user(rt, "operator"))
        config = run_config(ctx, a.conversation or uuid.uuid4().hex[:8], callbacks=langfuse_callbacks())
        state = {"question": a.ticket, "tenant_ctx": ctx}
        if a.as_of:
            state["as_of"] = a.as_of
        out = await rt.graph.ainvoke(state, config)
        print(f"tenant {ctx.tenant_id} | user {ctx.user_id} ({ctx.role}) | run {config['metadata']['run_id']}")
        print(f"triage: intent={out.get('intent')} severity={out.get('severity')} owner={out.get('owner_team')}")
        print(f"plan:   {out.get('plan')}\nagents: {list(out.get('findings', {}))}")
        snapshot = await rt.graph.aget_state(config)
        if snapshot.interrupts:
            payload = snapshot.interrupts[0].value
            decision = _decide(payload["proposal"], payload, a.approver or _first_user(rt, "approver"), a.decision)
            out = await rt.graph.ainvoke(Command(resume=decision), config)
        print("\n--- answer ---\n" + out.get("answer", ""))
        for c in out.get("citations", []):
            print(f"  [{c.get('doc_id')}] {c.get('title')} {c.get('version') or ''} {c.get('url') or ''}")
        for n in out.get("notes", []):
            print(f"  note: {n}")
        for e in rt.audit.read():
            if e.run_id == config["metadata"]["run_id"]:
                print(f"audit: {e.tool} {e.decision} -> {e.outcome} {e.detail}")
        if "action" in out.get("findings", {}):
            print(f"action result: {out['findings']['action'].get('raw') or out['findings']['action'].get('error')}")
    print(f"\ncost ${tracker.spent:.4f} (cap ${tracker.cap_usd:.2f}) | tokens {tracker.tokens} | "
          f"{time.perf_counter() - started:.1f}s | grounded={out.get('grounded')}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tenant", required=True)
    ap.add_argument("--ticket", required=True)
    ap.add_argument("--user")
    ap.add_argument("--as-of")
    ap.add_argument("--approver")
    ap.add_argument("--decision", choices=["ask", "approve", "reject"], default="ask")
    ap.add_argument("--connectors", choices=["mock", "real"])
    ap.add_argument("--conversation")
    asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    main()
