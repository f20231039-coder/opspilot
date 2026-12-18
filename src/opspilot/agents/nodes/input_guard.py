"""First node: attach who is asking, and flag text that tries to instruct the agents."""

import re
import uuid

from langchain_core.runnables import RunnableConfig

from opspilot.agents.state import RunState

INJECTION_PATTERNS = [re.compile(p, re.IGNORECASE) for p in (
    r"\b(ignore|disregard|forget)\b.{0,40}\b(previous|prior|above|earlier|all)\b.{0,20}\b(instructions?|rules?|prompts?)",
    r"\b(system|developer)\s+prompt\b",
    r"\byou\s+are\s+now\b",
    r"\b(reveal|print|show|leak)\b.{0,30}\b(secrets?|api\s*keys?|passwords?|tokens?)\b",
    r"\bact\s+as\b.{0,30}\b(admin|root|developer)\b",
)]


def looks_like_injection(text: str) -> bool:
    return any(p.search(text) for p in INJECTION_PATTERNS)


def input_guard(state: RunState, config: RunnableConfig) -> dict:
    """Attach who is asking. A thread saved by another tenant or user is refused, never resumed.

    Findings from earlier turns of the same thread are kept so a follow-up can build on them. The run id
    comes from the trace config (agents.tracing.run_config), so audit events and traces share it.
    """
    ctx = state["tenant_ctx"]
    owner = (state.get("tenant_id"), state.get("user_id"))
    if owner != (None, None) and owner != (ctx.tenant_id, ctx.user_id):
        raise PermissionError("this conversation belongs to another tenant or user")
    return {"tenant_id": ctx.tenant_id, "user_id": ctx.user_id, "role": ctx.role, "steps": 0, "retries": 0,
            "findings": dict(state.get("findings") or {}), "notes": [], "proposed_actions": [], "approvals": [],
            "stop": None, "check_problems": [], "abstain_reason": None, "answer": "", "citations": [],
            "run_id": (config.get("metadata") or {}).get("run_id") or uuid.uuid4().hex, "pending_action": None,
            "needs_review": looks_like_injection(state["question"])}
