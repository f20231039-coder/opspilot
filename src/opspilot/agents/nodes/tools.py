"""Calling registry tools from agent nodes."""

import json
from typing import Any

from langchain_core.tools import BaseTool, ToolException

from opspilot.security.scan import clean_untrusted
from opspilot.security.spotlight import spotlight


class ToolUnavailable(LookupError):
    """The tool is not visible to this tenant, role and agent."""


def find_tool(registry, ctx, agent: str, name: str) -> BaseTool:
    for tool in registry.visible_tools(ctx, agent):
        if tool.name == name:
            return tool
    raise ToolUnavailable(f"{name} is not available to the {agent} agent for this user")


async def call_tool(tool: BaseTool, args: dict) -> Any:
    """Invoke a tool and raise ToolException on a tool error (instead of returning its message)."""
    strict = tool.model_copy(update={"handle_tool_error": False})
    return await strict.ainvoke(args)


def finding(tool_name: str, raw: Any, *, error: str | None = None) -> dict:
    """A specialist's finding: the raw result for code, and a spotlighted copy for any prompt."""
    text = clean_untrusted(error) if error is not None else json.dumps(_cleaned(raw), default=str, ensure_ascii=False)
    return {"raw": raw, "error": error, "content": spotlight(text, source=tool_name)}


def _cleaned(value: Any) -> Any:
    """Each string inside a tool result scanned on its own, so one poisoned value never blanks the rest."""
    if isinstance(value, str):
        return clean_untrusted(value)
    if isinstance(value, dict):
        return {k: _cleaned(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_cleaned(v) for v in value]
    return value


__all__ = ["ToolException", "ToolUnavailable", "call_tool", "find_tool", "finding"]
