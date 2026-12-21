"""Knowledge agent: asks the versioned-knowledge server (version-aware answer with citations)."""

from opspilot.agents.nodes.tools import (
    ToolException,
    ToolUnavailable,
    call_tool,
    find_tool,
    finding,
)
from opspilot.agents.state import RunState
from opspilot.common.llm import run_tracker
from opspilot.knowledge.asof import AS_OF_ERROR

ASK = "versioned-knowledge.ask"


def _cost(raw) -> float:
    return float((raw.get("cost_usd") if isinstance(raw, dict) else getattr(raw, "cost_usd", 0.0)) or 0.0)


def make_knowledge_agent(registry):
    async def knowledge_agent(state: RunState) -> dict:
        args = {"question": state["question"]}
        if state.get("as_of"):
            args["as_of"] = state["as_of"]
        try:
            raw = await call_tool(find_tool(registry, state["tenant_ctx"], "knowledge", ASK), args)
            run_tracker().charge_usd(_cost(raw))  # may stop the run at the cost cap (graph._capped)
            result = finding(ASK, raw)
        except (ToolException, ToolUnavailable) as exc:
            result = finding(ASK, None, error=str(exc))
            if AS_OF_ERROR in str(exc):  # the date or version cannot be used: say so instead of guessing
                problem = str(exc).split(AS_OF_ERROR, 1)[1]
                if state.get("as_of_extracted"):  # triage copied a phrase from the ticket: answer without it
                    note = f"Could not use '{state['as_of']}' as a date or version ({problem}); answered for the latest docs."
                    try:
                        raw = await call_tool(find_tool(registry, state["tenant_ctx"], "knowledge", ASK),
                                              {"question": state["question"]})
                        run_tracker().charge_usd(_cost(raw))
                        result = finding(ASK, raw)
                    except (ToolException, ToolUnavailable) as again:
                        result = finding(ASK, None, error=str(again))
                    return {"findings": {**state.get("findings", {}), "knowledge": result},
                            "notes": list(state.get("notes", [])) + [note]}
                return {"findings": {**state.get("findings", {}), "knowledge": result},
                        "abstain_reason": "invalid_as_of", "notes": list(state.get("notes", [])) + [problem]}
        return {"findings": {**state.get("findings", {}), "knowledge": result}}
    return knowledge_agent
