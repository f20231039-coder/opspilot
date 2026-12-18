"""Shared offline world for end-to-end tests: scripted models, a stand-in knowledge server, a seeded DB,
and a runtime wired exactly as in production (real MCP servers, registry, checkpointer, audit)."""

import json
import sqlite3
from contextlib import AsyncExitStack

from mcp import Client
from mcp.server.mcpserver import MCPServer

from opspilot.agents.nodes.action_planner import ActionDraft
from opspilot.agents.nodes.data_agent import SqlDraft
from opspilot.agents.nodes.grounding import Grounding, SentenceSupport
from opspilot.agents.nodes.synthesize import Synthesis
from opspilot.agents.runtime import open_runtime
from opspilot.agents.state import NextStep, Triage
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


async def open_world(stack: AsyncExitStack, tmp_path, tenant: str = "tenant_a"):
    """(runtime, issues filed on the GitHub mock, settings) with every tool admin-pinned."""
    db = tmp_path / "company.sqlite"
    if not db.exists():
        seed_db(db)
    tenants = load_tenants()
    tenants[tenant] = tenants[tenant].model_copy(update={"db_path": db})
    settings = Settings(data_dir=tmp_path)
    settings.github.sandbox_repo = "example-owner/opspilot-sandbox"
    github, issues = create_github_mock()
    clients = {"versioned-knowledge": await stack.enter_async_context(Client(knowledge_stand_in())),
               "company-data": await stack.enter_async_context(
                   Client(create_company_data_server(tenant, tenants=tenants, settings=settings))),
               "github": await stack.enter_async_context(Client(github))}
    pins = PinStore(tmp_path / f"pins_{tenant}.json")
    rt = await open_runtime(stack, settings, tenant, clients=clients, tenants=tenants, small=Models(),
                            strong=Models(), pins=pins)
    admin = next(u.user_id for u in tenants[tenant].demo_users if u.role == "admin")
    for tool in rt.registry.tools:
        pins.approve(tool, by=rt.context(admin))
    return rt, issues, settings
