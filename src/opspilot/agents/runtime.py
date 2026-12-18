"""Wire a working agent runtime for one tenant: MCP clients -> tools -> registry (pinned) -> graph.

Used by scripts/demo_run.py and the API. Anything can be injected (clients, models, pins, tenants,
checkpointer), which is how the offline end-to-end test runs the same wiring with fakes.
"""

import json
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any

from langgraph.graph.state import CompiledStateGraph
from mcp import Client

from opspilot.agents.graph import ActionGate, AgentDeps, build_graph
from opspilot.agents.nodes.abstain import abstain
from opspilot.agents.nodes.action_planner import make_action_planner
from opspilot.agents.nodes.data_agent import make_data_agent
from opspilot.agents.nodes.grounding import make_grounding_check
from opspilot.agents.nodes.knowledge_agent import make_knowledge_agent
from opspilot.agents.nodes.synthesize import make_synthesize
from opspilot.agents.threads import open_checkpointer
from opspilot.common.config import Settings
from opspilot.mcp_client.loader import load_tools
from opspilot.mcp_client.pinning import PinStore
from opspilot.mcp_client.registry import Registry, load_specs
from opspilot.mcp_client.servers import open_github
from opspilot.policy.audit import AuditLog
from opspilot.tenancy.context import TenantConfig, TenantContext, UnknownUser, load_tenants


@dataclass
class Runtime:
    tenant: str
    graph: CompiledStateGraph
    registry: Registry
    audit: AuditLog
    pins: Any
    settings: Settings
    tenants: dict[str, TenantConfig]

    def context(self, user_id: str) -> TenantContext:
        cfg = self.tenants[self.tenant]
        user = next((u for u in cfg.demo_users if u.user_id == user_id), None)
        if user is None:
            raise UnknownUser(f"{user_id} is not a user of {self.tenant}")
        return TenantContext(tenant_id=self.tenant, user_id=user_id, role=user.role, config=cfg)


def security_log(settings: Settings):
    """Pin events (tool pinned / pin mismatch) appended to data/security_events.jsonl."""
    path = settings.data_dir / "security_events.jsonl"

    def write(event: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
    return write


async def open_default_clients(stack: AsyncExitStack, settings: Settings, tenant: str,
                               tenants: dict[str, TenantConfig]) -> dict[str, Client]:
    from opspilot.mcp_servers.company_data_server import create_company_data_server
    from opspilot.mcp_servers.knowledge_server import create_knowledge_server, deps_from_settings

    knowledge = create_knowledge_server(tenant, deps_from_settings())
    data = create_company_data_server(tenant, tenants=tenants, settings=settings)
    return {"versioned-knowledge": await stack.enter_async_context(Client(knowledge)),
            "company-data": await stack.enter_async_context(Client(data)),
            "github": await open_github(stack, settings)}


async def open_runtime(stack: AsyncExitStack, settings: Settings, tenant: str, *,
                       clients: dict[str, Client] | None = None, tenants: dict[str, TenantConfig] | None = None,
                       small=None, strong=None, pins=None, checkpointer=None) -> Runtime:
    tenants = tenants or load_tenants()
    if tenant not in tenants:
        raise KeyError(f"unknown tenant {tenant}")
    clients = clients if clients is not None else await open_default_clients(stack, settings, tenant, tenants)
    tools = await load_tools(clients)
    pins = pins or PinStore(settings.data_dir / "tool_pins.json", audit=security_log(settings))
    registry = Registry(tools, load_specs(), tenants, pins)
    audit = AuditLog(settings.audit_path)
    if small is None or strong is None:
        from opspilot.common.llm import get_chat_model
        small = small or get_chat_model("small", settings=settings)
        strong = strong or get_chat_model("strong", settings=settings)
    if checkpointer is None:
        checkpointer = await stack.enter_async_context(open_checkpointer(settings.data_dir / "checkpoints.sqlite"))
    deps = AgentDeps(small=small, settings=settings,
                     knowledge=make_knowledge_agent(registry),
                     data=make_data_agent(registry, small, strong, settings),
                     action=make_action_planner(registry, strong, settings),
                     synthesize=make_synthesize(strong), abstain=abstain,
                     grounding=make_grounding_check(small, settings),
                     action_gate=ActionGate.build(registry, audit, settings))
    return Runtime(tenant=tenant, graph=build_graph(deps, checkpointer=checkpointer), registry=registry,
                   audit=audit, pins=pins, settings=settings, tenants=tenants)
