from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, model_validator

from opspilot.api.deps import Caller, require
from opspilot.tenancy.context import role_at_least

router = APIRouter()


class DecisionRequest(BaseModel):
    """The approver is always the caller; an approver_id in the body is ignored."""

    decision: Literal["approve", "edit", "reject"]
    edited_args: dict[str, Any] | None = None
    args_hash: str | None = None  # the hash shown on the card; an approval covers exactly those arguments

    @model_validator(mode="after")
    def _approve_names_what_it_approves(self):
        if self.decision == "approve" and not self.args_hash:
            raise ValueError("an approval must send args_hash, the hash shown with the proposal")
        if self.decision == "edit" and self.edited_args is None:
            raise ValueError("an edit must send edited_args, the arguments being approved")
        return self


def _item(rec) -> dict:
    p = rec.interrupt["proposal"]
    return {"proposal_id": p["id"], "run_id": rec.run_id, "requested_by": rec.user_id, "tool": p["tool"],
            "args": p["args"], "reason": p.get("reason"), "evidence_refs": p.get("evidence_refs", []),
            "args_hash": rec.interrupt["args_hash"]}


@router.get("/approvals")
async def approvals(request: Request, ctx: Caller) -> list[dict]:
    """Approvers and admins: the tenant's queue. Others: only proposals from their own runs."""
    pending = request.app.state.manager.pending(ctx.tenant_id)
    if not role_at_least(ctx.role, "approver"):
        pending = [r for r in pending if r.user_id == ctx.user_id]
    return [_item(r) for r in pending]


@router.post("/approvals/{proposal_id}", status_code=202)
async def decide(proposal_id: str, body: DecisionRequest, request: Request,
                 ctx: Caller) -> dict:
    manager = request.app.state.manager
    rec = manager.by_proposal(ctx.tenant_id, proposal_id)
    if rec is None:
        raise HTTPException(404, "no pending proposal with that id")
    require(ctx, "approver")
    await manager.resume(rec, {"decision": body.decision, "approver_id": ctx.user_id,
                               "edited_args": body.edited_args, "seen_args_hash": body.args_hash})
    return {"run_id": rec.run_id, "status": "resumed"}
