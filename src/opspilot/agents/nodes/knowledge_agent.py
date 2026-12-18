"""Knowledge agent: asks the versioned-knowledge server (version-aware answer with citations)."""

from opspilot.agents.nodes.tools import (
    ToolException,
    ToolUnavailable,
    call_tool,
    find_tool,
    finding,
)
from opspilot.agents.state import RunState

ASK = "versioned-knowledge.ask"


def make_knowledge_agent(registry):
    async def knowledge_agent(state: RunState) -> dict:
        args = {"question": state["question"]}
        if state.get("as_of"):
            args["as_of"] = state["as_of"]
        try:
            raw = await call_tool(find_tool(registry, state["tenant_ctx"], "knowledge", ASK), args)
            result = finding(ASK, raw)
        except (ToolException, ToolUnavailable) as exc:
            result = finding(ASK, None, error=str(exc))
        return {"findings": {**state.get("findings", {}), "knowledge": result}}
    return knowledge_agent
