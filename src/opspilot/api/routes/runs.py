from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from opspilot.api.deps import Caller, require
from opspilot.api.limits import client_of
from opspilot.api.sse import follow
from opspilot.knowledge.asof import AsOfError
from opspilot.tenancy.context import TenantContext, role_at_least

router = APIRouter()


class RunRequest(BaseModel):
    ticket: str
    as_of: str | None = None


@router.post("/runs", status_code=202)
async def start_run(body: RunRequest, request: Request, ctx: Caller) -> dict:
    require(ctx, "operator")
    if body.as_of:
        try:
            request.app.state.check_as_of(ctx.tenant_id, body.as_of)
        except AsOfError as exc:
            raise HTTPException(422, f"as_of: {exc}") from exc
    limiter = request.app.state.limiter
    if limiter is not None and (why := limiter.check(client_of(request.headers, request.client and request.client.host))):
        raise HTTPException(429, why)
    rec = await request.app.state.manager.start(ctx, body.ticket, body.as_of)
    return {"run_id": rec.run_id}


def visible_run(request: Request, ctx: TenantContext, run_id: str):
    """The run, if the caller may see it: same tenant, and its requester or an approver/admin. Else 404."""
    rec = request.app.state.manager.runs.get(run_id)
    if rec is None or rec.tenant != ctx.tenant_id or (rec.user_id != ctx.user_id and not role_at_least(ctx.role, "approver")):
        raise HTTPException(404, "no such run")
    return rec


@router.get("/runs/{run_id}/events")
async def run_events(run_id: str, request: Request, ctx: Caller, after: int = 0):
    rec = visible_run(request, ctx, run_id)
    return StreamingResponse(follow(rec, after), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
