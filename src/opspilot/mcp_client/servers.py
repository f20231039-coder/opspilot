"""Which MCP servers the agents connect to, by settings.connectors.mode.

mock: GitHub is the in-process stand-in. real: the official remote GitHub MCP server over streamable
HTTP, authenticated with GITHUB_SANDBOX_TOKEN and limited (X-MCP-Tools) to the two tools we use;
the registry and the sandbox guard still apply on top.
"""

import os
from contextlib import AsyncExitStack
from dataclasses import dataclass

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from opspilot.common.config import Settings
from opspilot.mcp_servers.mocks.github_mock import create_github_mock

GITHUB_TOOLS = ("issue_write", "add_issue_comment")


class ConnectorConfigError(RuntimeError):
    """A real connector is selected but not configured."""


@dataclass(frozen=True)
class HttpConnection:
    url: str
    headers: dict[str, str]


def github_connection(settings: Settings) -> HttpConnection:
    if not settings.github.sandbox_repo:
        raise ConnectorConfigError("set github.sandbox_repo (owner/repo) before using the real GitHub connector")
    token = os.environ.get("GITHUB_SANDBOX_TOKEN")
    if not token:
        raise ConnectorConfigError("GITHUB_SANDBOX_TOKEN is not set (fine-grained token for the sandbox repo only)")
    return HttpConnection(url=settings.github.mcp_url,
                          headers={"Authorization": f"Bearer {token}", "X-MCP-Tools": ",".join(GITHUB_TOOLS)})


async def open_github(stack: AsyncExitStack, settings: Settings) -> Client:
    """A connected GitHub MCP client (mock or real), closed with the stack."""
    if settings.connectors.mode == "mock":
        server, _ = create_github_mock()
        return await stack.enter_async_context(Client(server))
    conn = github_connection(settings)
    http = await stack.enter_async_context(httpx2.AsyncClient(headers=conn.headers, timeout=30))
    return await stack.enter_async_context(Client(streamable_http_client(conn.url, http_client=http)))
