"""GitHub write tools may touch only the configured sandbox repository, and issue_write may only create."""

from typing import Any

from opspilot.common.config import Settings


def sandbox_problem(tool: str, args: dict[str, Any], settings: Settings) -> str | None:
    """Why this call is outside the sandbox, or None if it is inside (non-GitHub tools: None)."""
    if not tool.startswith("github."):
        return None
    sandbox = settings.github.sandbox_repo
    if not sandbox:
        return "no GitHub sandbox repository is configured"
    target = f"{args.get('owner', '')}/{args.get('repo', '')}"
    if target.lower() != sandbox.lower():
        return f"{target} is not the sandbox repository {sandbox}"
    if tool == "github.issue_write" and args.get("method") != "create":
        return "issue_write may only create issues here"
    return None
