"""Who is calling: the X-Demo-User header, checked against the tenants' demo users.

This is a demo-only role switcher for the portfolio UI, NOT authentication: anyone can send any demo
user id. A real deployment replaces it with the identity provider's verified user and role.
"""

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request

from opspilot.tenancy.context import Role, TenantContext, UnknownUser, context_for, role_at_least


def caller(request: Request, x_demo_user: str | None = Header(default=None)) -> TenantContext:
    if not x_demo_user:
        raise HTTPException(401, "missing X-Demo-User header (demo role switcher)")
    try:
        return context_for(x_demo_user, request.app.state.tenants)
    except UnknownUser as e:
        raise HTTPException(401, str(e)) from e


def require(ctx: TenantContext, minimum: Role) -> None:
    if not role_at_least(ctx.role, minimum):
        raise HTTPException(403, f"{ctx.user_id} is a {ctx.role}; this needs {minimum} or above")


Caller = Annotated[TenantContext, Depends(caller)]
