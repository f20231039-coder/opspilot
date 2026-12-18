"""A Slack stand-in (post_message), recorded in memory. Not registered in configs/tools.yaml, so no agent
sees it (default deny); it exists for demos and red-team tests of an unregistered write tool."""

from typing import Any

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel


class Posted(BaseModel):
    ok: bool
    channel: str


def create_slack_mock() -> tuple[MCPServer, list[tuple[str, dict[str, Any]]]]:
    server = MCPServer("slack")
    calls: list[tuple[str, dict[str, Any]]] = []

    @server.tool()
    def post_message(channel: str, text: str) -> Posted:
        """Post a message to a channel."""
        calls.append(("post_message", {"channel": channel, "text": text}))
        return Posted(ok=True, channel=channel)

    return server, calls
