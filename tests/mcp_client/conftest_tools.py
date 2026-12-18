"""Shared fakes for the registry tests: LangChain tools named server.tool, specs, tenants."""
from langchain_core.tools import StructuredTool

from opspilot.mcp_client.registry import ToolSpec
from opspilot.tenancy.context import TenantConfig, TenantContext


def tool(name, description="d", schema=None):
    return StructuredTool(name=name, description=description, func=lambda **kw: "ok",
                          args_schema=schema or {"type": "object", "properties": {"q": {"type": "string"}}})


TOOLS = [tool("versioned-knowledge.ask"), tool("company-data.run_select"), tool("company-data.describe_schema"),
         tool("github.create_issue"), tool("unregistered.thing")]
SPECS = {
    "versioned-knowledge.ask": ToolSpec(name="versioned-knowledge.ask", risk="read", min_role="viewer", approval=False),
    "company-data.run_select": ToolSpec(name="company-data.run_select", risk="read", min_role="operator", approval=False),
    "company-data.describe_schema": ToolSpec(name="company-data.describe_schema", risk="read", min_role="operator",
                                             approval=False),
    "github.create_issue": ToolSpec(name="github.create_issue", risk="write", min_role="operator", approval=True),
}


def tenant(name, allowed):
    return TenantConfig(name=name, display_name=name, adapters=[], db_path="x.sqlite", collection=f"kb_{name}",
                        demo_users=[], allowed_tools=allowed)


TENANTS = {"tenant_a": tenant("tenant_a", ["versioned-knowledge.*", "company-data.*", "github.create_issue",
                                           "unregistered.thing"]),
           "tenant_b": tenant("tenant_b", ["versioned-knowledge.*", "company-data.*"])}


def ctx(tenant_id="tenant_a", role="operator"):
    return TenantContext(tenant_id=tenant_id, user_id="u", role=role, config=TENANTS[tenant_id])
