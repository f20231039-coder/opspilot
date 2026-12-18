"""Offline end to end: ticket -> triage -> knowledge -> data -> proposal -> approve -> mock GitHub issue.

Real: MCP servers (company-data over a temp SQLite DB, the GitHub mock, a stand-in knowledge server),
the loader, the registry over configs/*.yaml, admin-pinned tools, every graph node, the SQLite
checkpointer and the audit log. Fake: the chat models (scripted per output schema).
"""

import asyncio
from contextlib import AsyncExitStack

from agent_world import ISSUE, TICKET, open_world
from langchain_core.callbacks import BaseCallbackHandler
from langgraph.types import Command

from opspilot.agents.tracing import run_config


class NodeTrace(BaseCallbackHandler):
    def __init__(self):
        self.seen: list[tuple[str, str | None, str | None]] = []

    def on_chain_start(self, serialized, inputs, *, metadata=None, **kwargs):
        meta = metadata or {}
        if meta.get("langgraph_node"):
            self.seen.append((meta["langgraph_node"], meta.get("tenant_id"), meta.get("run_id")))


def test_ticket_to_approved_issue_offline(tmp_path):
    trace = NodeTrace()

    async def go():
        async with AsyncExitStack() as stack:
            rt, issues, _ = await open_world(stack, tmp_path)
            operator = rt.context("orbit-operator")
            config = run_config(operator, "conv-1", run_id="run-1", callbacks=[trace])
            paused = await rt.graph.ainvoke({"question": TICKET, "tenant_ctx": operator}, config)
            card = (await rt.graph.aget_state(config)).interrupts[0].value
            proposal = card["proposal"]
            done = await rt.graph.ainvoke(Command(resume={"decision": "approve", "approver_id": "orbit-approver",
                                                          "seen_args_hash": card["args_hash"]}), config)
            return rt, paused, proposal, done, issues

    rt, paused, proposal, done, issues = asyncio.run(go())
    assert proposal["tool"] == "github.issue_write" and proposal["args"] == ISSUE
    assert set(paused["findings"]) == {"knowledge", "data"}
    assert paused["findings"]["data"]["raw"]["rows"][0][:2] == ["payments", "2.9.0"]
    assert issues == [("issue_write", ISSUE)]
    assert done["grounded"] is True and "2.9.0" in done["answer"]
    [event] = rt.audit.read()
    assert (event.outcome, event.run_id, event.tenant) == ("executed", "run-1", "tenant_a")
    nodes = {n for n, _, _ in trace.seen}
    assert {"input_guard", "triage", "supervisor", "knowledge", "data", "action", "policy_check", "approval",
            "execute_tool", "synthesize", "grounding_check"} <= nodes
    assert all(t == "tenant_a" and r == "run-1" for _, t, r in trace.seen)
