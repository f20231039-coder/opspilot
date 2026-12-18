import asyncio

import pytest
from approval_world import APPROVE, Strong, World, ctx
from langgraph.types import Command
from mcp import Client

from opspilot.agents.threads import open_checkpointer, thread_config
from opspilot.common.config import Settings
from opspilot.mcp_client.loader import load_tools
from opspilot.mcp_client.servers import ConnectorConfigError, github_connection
from opspilot.mcp_servers.mocks.github_mock import create_github_mock
from opspilot.mcp_servers.mocks.slack_mock import create_slack_mock

SANDBOX = "example-owner/opspilot-sandbox"
ISSUE = {"method": "create", "owner": "example-owner", "repo": "opspilot-sandbox",
         "title": "Payments 5xx after 2.9.0", "body": "Error spike on /payments/authorize"}


def settings():
    s = Settings()
    s.github.sandbox_repo = SANDBOX
    return s


def run(tmp_path, args, decision=APPROVE):
    mock, calls = create_github_mock()

    async def go():
        async with Client(mock) as client, open_checkpointer(tmp_path / "cp.sqlite") as saver:
            tools = await load_tools({"github": client})
            world = World(tmp_path, strong=Strong(tool="github.issue_write", args=args), tools=tools, settings=settings())
            graph, c = world.graph(saver), ctx("orbit-operator")
            await graph.ainvoke({"question": "File an issue for the payments errors", "tenant_ctx": c}, thread_config(c, "t1"))
            snapshot = await graph.aget_state(thread_config(c, "t1"))
            if snapshot.interrupts:  # the approver approves the arguments the card showed
                shown = {"seen_args_hash": snapshot.interrupts[0].value["args_hash"]} if decision["decision"] == "approve" else {}
                await graph.ainvoke(Command(resume={**decision, **shown}), thread_config(c, "t1"))
            return world, bool(snapshot.interrupts)
    world, paused = asyncio.run(go())
    return world, calls, paused


def test_mock_exposes_the_real_servers_tool_names():
    async def go():
        mock, _ = create_github_mock()
        async with Client(mock) as client:
            return sorted(t.name for t in (await client.list_tools()).tools)
    assert asyncio.run(go()) == ["add_issue_comment", "issue_write"]


def test_full_action_flow_creates_an_issue_in_the_sandbox_mock(tmp_path):
    world, calls, paused = run(tmp_path, ISSUE)
    assert paused and calls == [("issue_write", ISSUE)]
    [event] = world.audit.read()
    assert event.outcome == "executed" and event.tool == "github.issue_write"


def test_another_repo_is_rejected_before_reaching_the_server(tmp_path):
    world, calls, paused = run(tmp_path, {**ISSUE, "repo": "production-app"})
    assert not paused and calls == []
    [event] = world.audit.read()
    assert event.outcome == "denied" and "sandbox" in event.detail


def test_an_approver_cannot_edit_the_target_to_another_repo(tmp_path):
    edited = {**ISSUE, "owner": "someone-else"}
    world, calls, _ = run(tmp_path, ISSUE, {"decision": "edit", "approver_id": "orbit-approver", "edited_args": edited})
    assert calls == [] and world.audit.read()[0].outcome == "denied"


def test_issue_write_may_only_create(tmp_path):
    world, calls, paused = run(tmp_path, {**ISSUE, "method": "update", "issue_number": 1})
    assert not paused and calls == [] and "create" in world.audit.read()[0].detail


def test_real_mode_needs_a_token_and_exposes_only_the_two_tools(monkeypatch):
    s = settings()
    s.connectors.mode = "real"
    monkeypatch.delenv("GITHUB_SANDBOX_TOKEN", raising=False)
    with pytest.raises(ConnectorConfigError, match="GITHUB_SANDBOX_TOKEN"):
        github_connection(s)
    monkeypatch.setenv("GITHUB_SANDBOX_TOKEN", "test-token")
    conn = github_connection(s)
    assert conn.url.startswith("https://api.githubcopilot.com/mcp/")
    assert conn.headers["Authorization"] == "Bearer test-token"
    assert conn.headers["X-MCP-Tools"] == "issue_write,add_issue_comment"


def test_real_mode_needs_a_sandbox_repo(monkeypatch):
    s = Settings()
    s.connectors.mode = "real"
    monkeypatch.setenv("GITHUB_SANDBOX_TOKEN", "test-token")
    with pytest.raises(ConnectorConfigError, match="sandbox_repo"):
        github_connection(s)


def test_slack_mock_records_messages():
    async def go():
        mock, calls = create_slack_mock()
        async with Client(mock) as client:
            await client.call_tool("post_message", {"channel": "#incidents", "text": "hi"})
        return calls
    assert asyncio.run(go()) == [("post_message", {"channel": "#incidents", "text": "hi"})]
