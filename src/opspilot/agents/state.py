"""The run state shared by every node of the supervisor graph (docs/ARCHITECTURE.md section 2)."""

from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field

from opspilot.common.contracts import Citation
from opspilot.tenancy.context import TenantContext

Intent = Literal["knowledge", "data", "action", "multi", "out_of_scope"]
Agent = Literal["knowledge", "data", "action"]

# Which specialists each triage intent may use; anything else the supervisor picks becomes "finish".
ALLOWED_AGENTS: dict[str, set[str]] = {
    "knowledge": {"knowledge"},
    "data": {"data"},
    "action": {"knowledge", "data", "action"},
    "multi": {"knowledge", "data", "action"},
    "out_of_scope": set(),
}


class Triage(BaseModel):
    intent: Intent
    severity: Literal["sev1", "sev2", "sev3", "sev4"]
    owner_team: str
    as_of: str | None = Field(default=None, description="Date or version the request is about, verbatim, or null.")
    plan: list[str] = Field(default_factory=list, description="Ordered sub-goals.")


class NextStep(BaseModel):
    next: Literal["knowledge", "data", "action", "finish"]
    reason: str


class RunState(TypedDict, total=False):
    messages: list
    tenant_ctx: TenantContext
    tenant_id: str
    user_id: str
    role: str
    question: str
    as_of: str | None
    as_of_extracted: bool   # as_of was read from the ticket by triage, not given by the user
    intent: str
    severity: str
    owner_team: str
    plan: list[str]
    next_agent: str
    findings: dict[str, Any]
    evidence: list
    proposed_actions: list
    approvals: list
    answer: str
    citations: list[Citation]
    grounded: bool
    steps: int
    visits: dict[str, int]  # how often the supervisor sent the run to each specialist
    retries: int
    needs_review: bool
    cost_usd: float
    notes: list[str]        # run notes shown with the answer (step cap, cost cap, coerced choices)
    stop: str | None        # why the run must stop early ("cost_cap"), if it must
    check_problems: list[str]  # why the last answer failed grounding/output checks (fed back to synthesize)
    abstain_reason: str | None
    run_id: str              # one id per turn, written to every audit event
    pending_action: str | None  # id of the proposal awaiting policy/approval, if any
