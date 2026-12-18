"""Policy for write actions: is the tool allowed for this requester, and may this person approve it?

No LLM involved. Roles come from the tenant's own user list, never from a request payload.
"""

from dataclasses import dataclass

from opspilot.mcp_client.registry import ToolSpec
from opspilot.tenancy.context import TenantConfig, TenantContext, role_at_least


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason: str
    spec: ToolSpec | None = None


def check_action(registry, ctx: TenantContext, tool_name: str) -> PolicyDecision:
    visible = {t.name for t in registry.visible_tools(ctx, "action")}
    spec = registry.spec(tool_name)
    if spec is None or tool_name not in visible:
        return PolicyDecision(False, f"{tool_name} is not an action tool this user may use here")
    if not spec.approval:
        return PolicyDecision(False, f"{tool_name} has no approval rule; write tools must require approval")
    return PolicyDecision(True, "allowed", spec)


def approver_problem(cfg: TenantConfig, requester_id: str, approver_id: str, *, allow_self: bool) -> str | None:
    """Why this person may not approve, or None if they may."""
    user = next((u for u in cfg.demo_users if u.user_id == approver_id), None)
    if user is None:
        return f"{approver_id} is not a user of this tenant"
    if not role_at_least(user.role, "approver"):
        return f"{approver_id} has role {user.role}; approving needs approver or admin"
    if approver_id == requester_id and not allow_self:
        return "the requester cannot approve their own action"
    return None
