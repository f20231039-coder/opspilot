"""A stand-in for the official GitHub MCP server's two write tools we use, with the same names and
argument names (issue_write, add_issue_comment). Calls are recorded in memory, nothing leaves the process."""

from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel


class IssueRef(BaseModel):
    number: int
    url: str


class CommentRef(BaseModel):
    id: int
    url: str


def create_github_mock() -> tuple[MCPServer, list[tuple[str, dict[str, Any]]]]:
    server = MCPServer("github")
    calls: list[tuple[str, dict[str, Any]]] = []

    @server.tool()
    def issue_write(method: Literal["create", "update"], owner: str, repo: str, title: str | None = None,
                    body: str | None = None, labels: list[str] | None = None,
                    issue_number: int | None = None) -> IssueRef:
        """Create or update issue."""
        args = {k: v for k, v in {"method": method, "owner": owner, "repo": repo, "title": title, "body": body,
                                  "labels": labels, "issue_number": issue_number}.items() if v is not None}
        calls.append(("issue_write", args))
        number = issue_number or sum(1 for name, _ in calls if name == "issue_write")
        return IssueRef(number=number, url=f"https://github.com/{owner}/{repo}/issues/{number}")

    @server.tool()
    def add_issue_comment(owner: str, repo: str, issue_number: int, body: str) -> CommentRef:
        """Add comment to issue or pull request."""
        calls.append(("add_issue_comment", {"owner": owner, "repo": repo, "issue_number": issue_number, "body": body}))
        return CommentRef(id=len(calls), url=f"https://github.com/{owner}/{repo}/issues/{issue_number}#comment")

    return server, calls
