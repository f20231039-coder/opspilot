"""Admin step: pin (approve) the current name, description and schema of every connected MCP tool.

Unpinned or changed tools stay hidden from every agent until an admin pins them again.
    uv run python scripts/pin_tools.py --tenant tenant_a --admin orbit-admin [--connectors mock|real]
"""

import argparse
import asyncio
from contextlib import AsyncExitStack

from opspilot.agents.runtime import open_default_clients, security_log
from opspilot.common.config import get_settings
from opspilot.mcp_client.loader import load_tools
from opspilot.mcp_client.pinning import PinStore, pin_hash
from opspilot.tenancy.context import TenantContext, load_tenants


async def pin(tenant: str, admin: str, connectors: str | None) -> None:
    settings = get_settings()
    if connectors:
        settings.connectors.mode = connectors
    tenants = load_tenants()
    cfg = tenants[tenant]
    role = next((u.role for u in cfg.demo_users if u.user_id == admin), None)
    if role is None:
        raise SystemExit(f"{admin} is not a user of {tenant}")
    by = TenantContext(tenant_id=tenant, user_id=admin, role=role, config=cfg)
    store = PinStore(settings.data_dir / "tool_pins.json", audit=security_log(settings))
    async with AsyncExitStack() as stack:
        tools = await load_tools(await open_default_clients(stack, settings, tenant, tenants))
        for tool in tools:
            store.approve(tool, by=by)  # PermissionError unless admin
            print(f"pinned {tool.name:40s} {pin_hash(tool)[:12]}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tenant", required=True)
    ap.add_argument("--admin", required=True)
    ap.add_argument("--connectors", choices=["mock", "real"])
    a = ap.parse_args()
    asyncio.run(pin(a.tenant, a.admin, a.connectors))


if __name__ == "__main__":
    main()
