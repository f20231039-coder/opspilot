"""Approval: pause the run (LangGraph interrupt) until a person approves, edits or rejects the proposal.

The resume value is an ApprovalDecision. The hash of the final arguments (edited or as proposed) is
stored with the decision; execute_tool re-checks it before running anything.
"""

from langgraph.types import interrupt

from opspilot.agents.nodes.policy_check import pending
from opspilot.agents.nodes.tools import finding
from opspilot.agents.state import RunState
from opspilot.policy.approvals import ApprovalDecision, args_hash
from opspilot.policy.audit import AuditEvent


def approval(state: RunState) -> dict:
    proposal = pending(state)
    raw = interrupt({"proposal": proposal, "args_hash": args_hash(proposal["args"]),
                     "requested_by": state["user_id"], "tenant": state["tenant_id"]})
    decision = ApprovalDecision.model_validate(raw)
    final_args = decision.edited_args if decision.decision == "edit" and decision.edited_args is not None else proposal["args"]
    # an approval covers the arguments that were shown; execute_tool aborts if the proposal differs from them
    approved = decision.seen_args_hash if decision.decision == "approve" else args_hash(final_args)
    record = {"proposal_id": proposal["id"], **decision.model_dump(), "args_hash": approved}
    return {"approvals": list(state.get("approvals", [])) + [record]}


def make_reject_recorder(audit):
    """Audit a rejection (the one event for that proposal) and tell the user nothing was done."""
    def rejected(state: RunState) -> dict:
        proposal, record = pending(state), state["approvals"][-1]
        audit.write(AuditEvent(tenant=state["tenant_id"], user=state["user_id"], run_id=state["run_id"],
                               tool=proposal["tool"], args_hash=record["args_hash"], decision="reject",
                               outcome="rejected", proposal_id=proposal["id"], approver=record["approver_id"]))
        note = f"Action {proposal['tool']} was rejected by {record['approver_id']}; not executed."
        # also a finding: the grounding check accepts only claims the findings support, and "nothing was
        # filed" is one the answer should make
        rejected_finding = finding(proposal["tool"], None, error=note)
        return {"pending_action": None, "notes": list(state.get("notes", [])) + [note],
                "findings": {**state.get("findings", {}), "action": rejected_finding}}
    return rejected


def approval_route(state: RunState) -> str:
    return "rejected" if state["approvals"][-1]["decision"] == "reject" else "execute_tool"
