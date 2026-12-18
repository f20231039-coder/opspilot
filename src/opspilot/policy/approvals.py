"""Proposed write actions, approval decisions and the argument hash that binds them."""

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, Field


def args_hash(args: dict[str, Any]) -> str:
    """sha256 of canonical JSON (sorted keys, no whitespace): what was approved is what runs."""
    canonical = json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ProposedAction(BaseModel):
    id: str
    tool: str
    args: dict[str, Any]
    reason: str
    evidence_refs: list[str] = Field(default_factory=list)


class ApprovalDecision(BaseModel):
    decision: Literal["approve", "edit", "reject"]
    approver_id: str
    edited_args: dict[str, Any] | None = None
