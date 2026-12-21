"""Action planner: propose one write action (tool, arguments, reason, evidence) for human approval."""

import json
import uuid

from pydantic import BaseModel, Field

from opspilot.agents.nodes.synthesize import findings_block
from opspilot.agents.prompts import load_prompt
from opspilot.agents.state import RunState
from opspilot.policy.approvals import ProposedAction
from opspilot.security.spotlight import SPOTLIGHT_RULE, spotlight


class ActionDraft(BaseModel):
    tool: str = Field(description="One of the listed action tools.")
    args_json: str = Field(description="The tool's arguments as a JSON object.")
    reason: str = Field(description="One line: why this action.")
    evidence_refs: list[str] = Field(default_factory=list, description="Findings that support it, e.g. data.")


def _tool_list(tools) -> str:
    lines = []
    for t in tools:
        schema = t.args_schema if isinstance(t.args_schema, dict) else (t.args_schema.model_json_schema() if t.args_schema else {})
        lines.append(f"- {t.name}: {t.description}\n  arguments schema: {json.dumps(schema)}")
    return "\n".join(lines)


def _targets(tools, settings) -> str:
    """Where write tools may act; anything else is denied by policy, so the model should not propose it."""
    repo = settings.github.sandbox_repo
    if repo and any(t.name.startswith("github.") for t in tools):
        owner, _, name = repo.partition("/")
        return (f"GitHub tools may act only on repository {repo} (owner: {owner}, repo: {name}); "
                "issue_write may only use method create.\n\n")
    return ""


def make_action_planner(registry, strong, settings):
    system = load_prompt("action_planner") + "\n" + SPOTLIGHT_RULE

    def action_planner(state: RunState) -> dict:
        notes = list(state.get("notes", []))
        if state.get("needs_review"):  # input_guard saw the request try to instruct the agents
            return {"pending_action": None, "notes": notes + [
                ("The request contains text that tries to instruct the assistant, so no action was proposed; "
                 "the answer uses documents and data only.")]}
        tools = registry.visible_tools(state["tenant_ctx"], "action")
        if not tools:
            return {"pending_action": None, "notes": notes + ["No action tools are available to you here; nothing was proposed."]}
        user = (f"Request:\n{spotlight(state['question'], source='request')}\n\nAction tools:\n{_tool_list(tools)}\n\n"
                f"{_targets(tools, settings)}Findings:\n{findings_block(state.get('findings', {}))}")
        draft: ActionDraft = strong.with_structured_output(ActionDraft).invoke([("system", system), ("human", user)])
        try:
            args = json.loads(draft.args_json)
            if not isinstance(args, dict):
                raise TypeError("arguments must be a JSON object")
        except (ValueError, TypeError) as exc:
            return {"pending_action": None, "notes": notes + [f"The proposed action had invalid arguments ({exc}); not executed."]}
        proposal = ProposedAction(id=uuid.uuid4().hex, tool=draft.tool, args=args, reason=draft.reason,
                                  evidence_refs=draft.evidence_refs)
        return {"pending_action": proposal.id,
                "proposed_actions": list(state.get("proposed_actions", [])) + [proposal.model_dump()]}

    return action_planner
