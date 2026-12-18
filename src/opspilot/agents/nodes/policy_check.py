"""Policy check: role, tenant allowlist, risk and the GitHub sandbox for the pending proposal. Denials are audited."""

from opspilot.agents.state import RunState
from opspilot.policy.approvals import args_hash
from opspilot.policy.audit import AuditEvent
from opspilot.policy.sandbox import sandbox_problem
from opspilot.policy.tool_policy import check_action


def pending(state: RunState) -> dict:
    return next(p for p in state["proposed_actions"] if p["id"] == state["pending_action"])


def make_policy_check(registry, audit, settings):
    def policy_check(state: RunState) -> dict:
        proposal = pending(state)
        decision = check_action(registry, state["tenant_ctx"], proposal["tool"])
        reason = decision.reason if not decision.allowed else sandbox_problem(proposal["tool"], proposal["args"], settings)
        if reason is None:
            return {}
        audit.write(AuditEvent(tenant=state["tenant_id"], user=state["user_id"], run_id=state["run_id"],
                               tool=proposal["tool"], args_hash=args_hash(proposal["args"]), decision="none",
                               outcome="denied", proposal_id=proposal["id"], detail=reason))
        return {"pending_action": None,
                "notes": list(state.get("notes", [])) + [f"Action {proposal['tool']} not executed: {reason}."]}

    return policy_check


def policy_route(state: RunState) -> str:
    return "approval" if state.get("pending_action") else "synthesize"
