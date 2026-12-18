"""Execute an approved action exactly once, after re-checking everything; every outcome is audited.

Only a successful execution returns to the supervisor; a denied, aborted or failed action is
recorded as an `action` finding with its error and the run goes to synthesis.

Checks, in order: already handled (idempotency key = proposal id in the audit log: a repeat does
nothing and writes nothing), policy for the requester, the approver (role >= approver, same tenant,
not the requester unless allowed), the GitHub sandbox (edited args included), and the hash of the final arguments against the approved hash.
"""

from opspilot.agents.nodes.policy_check import pending
from opspilot.agents.nodes.tools import ToolException, call_tool, find_tool, finding
from opspilot.agents.state import RunState
from opspilot.policy.approvals import args_hash
from opspilot.policy.audit import AuditEvent
from opspilot.policy.sandbox import sandbox_problem
from opspilot.policy.tool_policy import approver_problem, check_action


def make_execute_tool(registry, audit, settings):
    async def execute_tool(state: RunState) -> dict:
        proposal = pending(state)
        record = next(a for a in reversed(state["approvals"]) if a["proposal_id"] == proposal["id"])
        notes = list(state.get("notes", []))
        if audit.handled(proposal["id"], tenant=state["tenant_id"]):
            return {"pending_action": None}
        ctx = state["tenant_ctx"]
        final_args = record["edited_args"] if record["decision"] == "edit" and record["edited_args"] is not None else proposal["args"]
        final_hash = args_hash(final_args)

        def not_executed(outcome, reason):
            event(outcome, reason)
            return {"pending_action": None, "notes": notes + [f"Action {proposal['tool']} not executed: {reason}."],
                    "findings": {**state.get("findings", {}), "action": finding(proposal["tool"], None, error=reason)}}

        def event(outcome, detail=""):
            audit.write(AuditEvent(tenant=state["tenant_id"], user=state["user_id"], run_id=state["run_id"],
                                   tool=proposal["tool"], args_hash=final_hash, decision=record["decision"],
                                   outcome=outcome, proposal_id=proposal["id"], approver=record["approver_id"],
                                   detail=detail))

        policy = check_action(registry, ctx, proposal["tool"])
        problem = approver_problem(ctx.config, state["user_id"], record["approver_id"],
                                   allow_self=settings.approvals.allow_self_approval)
        if not policy.allowed or problem:
            return not_executed("denied", policy.reason if not policy.allowed else problem)
        outside = sandbox_problem(proposal["tool"], final_args, settings)
        if outside:
            return not_executed("denied", outside)
        if final_hash != record["args_hash"]:
            return not_executed("aborted", "the arguments changed after approval")
        try:
            result = await call_tool(find_tool(registry, ctx, "action", proposal["tool"]), final_args)
        except ToolException as exc:
            return not_executed("failed", f"the tool failed ({exc})")
        event("executed")
        return {"pending_action": None,
                "findings": {**state.get("findings", {}), "action": finding(proposal["tool"], result)}}

    return execute_tool


def execute_route(state: RunState) -> str:
    """Back to the supervisor only after a successful execution; anything else ends in synthesis."""
    action = state.get("findings", {}).get("action") or {}
    return "synthesize" if action.get("error") else "supervisor"
