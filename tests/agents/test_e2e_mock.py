"""Offline end to end: ticket -> triage -> knowledge -> data -> proposal -> approve -> mock GitHub issue.

Real: MCP servers (company-data over a temp SQLite DB, the GitHub mock, a stand-in knowledge server),
the loader, the registry over configs/*.yaml, admin-pinned tools, every graph node, the SQLite
checkpointer and the audit log. Fake: the chat models (scripted per output schema).
"""

import asyncio
import json
import sqlite3
from contextlib import AsyncExitStack

from langchain_core.callbacks import BaseCallbackHandler
from langgraph.types import Command
from mcp import Client
from mcp.server.mcpserver import MCPServer

from opspilot.agents.nodes.action_planner import ActionDraft
from opspilot.agents.nodes.data_agent import SqlDraft
from opspilot.agents.nodes.grounding import Grounding, SentenceSupport
from opspilot.agents.nodes.synthesize import Synthesis
from opspilot.agents.runtime import open_runtime
from opspilot.agents.state import NextStep, Triage
from opspilot.agents.tracing import run_config
from opspilot.common.config import Settings
from opspilot.mcp_client.pinning import PinStore
from opspilot.mcp_servers.company_data_server import create_company_data_server
from opspilot.mcp_servers.mocks.github_mock import create_github_mock
from opspilot.tenancy.context import load_tenants

TICKET = "Payments are failing with 5xx since this morning. Which deploy caused it? File an issue."
ISSUE = {"method": "create", "owner": "example-owner", "repo": "opspilot-sandbox",
         "title": "Payments 5xx after payments 2.9.0", "body": "2.9.0 deploy followed by 5xx on /payments/authorize"}
SQL = ("SELECT d.service, d.version, COUNT(*) AS errors FROM synthetic_deployments d "
       "JOIN synthetic_api_errors e ON e.ts >= d.deployed_at GROUP BY d.service, d.version ORDER BY errors DESC LIMIT 5")


def knowledge_stand_in() -> MCPServer:
    server = MCPServer("versioned-knowledge")

    @server.tool()
    def ask(question: str, as_of: str | None = None) -> dict:
        """Version-aware answer with citations."""
        return {"answer": "Roll back a bad deploy with the payments runbook.", "abstained": False,
                "citations": [{"doc_id": "runbook_payments", "title": "Payments runbook", "url": None}]}

    return server


def seed_db(path):
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE synthetic_deployments (service TEXT, version TEXT, deployed_at TEXT)")
        db.execute("CREATE TABLE synthetic_api_errors (endpoint TEXT, status INTEGER, ts TEXT)")
        db.execute("INSERT INTO synthetic_deployments VALUES ('payments', '2.9.0', '2018-10-14T13:00')")
        db.executemany("INSERT INTO synthetic_api_errors VALUES ('/payments/authorize', 503, ?)",
                       [(f"2018-10-14T14:{m:02d}",) for m in range(30)])


class Models:
    """One fake for both roles: answers by output schema; the supervisor walks knowledge -> data -> action."""

    def with_structured_output(self, schema):
        def invoke(messages):
            text = str(messages[-1][1])
            if schema is Triage:
                return Triage(intent="multi", severity="sev2", owner_team="payments",
                              plan=["check the runbook", "find the deploy", "file an issue"])
            if schema is NextStep:
                for agent in ("knowledge", "data", "action"):
                    if f"- {agent}:" not in text:
                        return NextStep(next=agent, reason=f"need {agent}")
                return NextStep(next="finish", reason="done")
            if schema is SqlDraft:
                return SqlDraft(sql=SQL, reason="errors after each deploy")
            if schema is ActionDraft:
                return ActionDraft(tool="github.issue_write", args_json=json.dumps(ISSUE), reason="track it",
                                   evidence_refs=["data"])
            if schema is Synthesis:
                return Synthesis(answer="Payments 2.9.0 preceded the 5xx spike [data]; an issue was filed [action].",
                                 cited=["data", "action"])
            if schema is Grounding:
                return Grounding(sentences=[SentenceSupport(sentence="s", supported=True)])
            raise AssertionError(schema)

        class Bound:
            def invoke(self, messages):
                return invoke(messages)
        return Bound()


class NodeTrace(BaseCallbackHandler):
    def __init__(self):
        self.seen: list[tuple[str, str | None, str | None]] = []

    def on_chain_start(self, serialized, inputs, *, metadata=None, **kwargs):
        meta = metadata or {}
        if meta.get("langgraph_node"):
            self.seen.append((meta["langgraph_node"], meta.get("tenant_id"), meta.get("run_id")))


def test_ticket_to_approved_issue_offline(tmp_path):
    db = tmp_path / "company.sqlite"
    seed_db(db)
    tenants = load_tenants()
    tenants["tenant_a"] = tenants["tenant_a"].model_copy(update={"db_path": db})
    settings = Settings(data_dir=tmp_path)
    settings.github.sandbox_repo = "example-owner/opspilot-sandbox"
    github, issues = create_github_mock()
    trace = NodeTrace()

    async def go():
        async with AsyncExitStack() as stack:
            clients = {"versioned-knowledge": await stack.enter_async_context(Client(knowledge_stand_in())),
                       "company-data": await stack.enter_async_context(
                           Client(create_company_data_server("tenant_a", tenants=tenants, settings=settings))),
                       "github": await stack.enter_async_context(Client(github))}
            pins = PinStore(tmp_path / "pins.json")
            rt = await open_runtime(stack, settings, "tenant_a", clients=clients, tenants=tenants,
                                    small=Models(), strong=Models(), pins=pins)
            admin = rt.context("orbit-admin")
            for tool in rt.registry.tools:
                pins.approve(tool, by=admin)
            operator = rt.context("orbit-operator")
            config = run_config(operator, "conv-1", run_id="run-1", callbacks=[trace])
            paused = await rt.graph.ainvoke({"question": TICKET, "tenant_ctx": operator}, config)
            proposal = (await rt.graph.aget_state(config)).interrupts[0].value["proposal"]
            done = await rt.graph.ainvoke(Command(resume={"decision": "approve", "approver_id": "orbit-approver"}), config)
            return rt, paused, proposal, done

    rt, paused, proposal, done = asyncio.run(go())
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
