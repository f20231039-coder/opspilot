"""Which tools an agent may see, for a given tenant and user (default deny)."""

import json
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Literal

import yaml
from langchain_core.tools import BaseTool
from pydantic import BaseModel, ConfigDict

from opspilot.tenancy.context import Role, TenantConfig, TenantContext, role_at_least

TOOLS_FILE = Path("configs/tools.yaml")
Agent = Literal["knowledge", "data", "action"]
# Read toolsets are by server; the action agent gets write tools only (never SQL or other reads).
AGENT_SERVERS: dict[str, tuple[str, ...]] = {"knowledge": ("versioned-knowledge",), "data": ("company-data",)}


class ToolSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    risk: Literal["read", "write"]
    min_role: Role
    approval: bool


def load_specs(path: Path = TOOLS_FILE) -> dict[str, ToolSpec]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return {name: ToolSpec(name=name, **fields) for name, fields in raw.items()}


def _allowed(cfg: TenantConfig, name: str) -> bool:
    return any(fnmatchcase(name, pattern) for pattern in cfg.allowed_tools)


def _in_toolset(spec: ToolSpec, agent: Agent) -> bool:
    if agent == "action":
        return spec.risk == "write"
    return spec.risk == "read" and spec.name.split(".", 1)[0] in AGENT_SERVERS[agent]


class Registry:
    def __init__(self, tools: list[BaseTool], specs: dict[str, ToolSpec], tenants: dict[str, TenantConfig], pins) -> None:
        self.tools, self.specs, self.tenants, self.pins = list(tools), specs, tenants, pins

    def spec(self, name: str) -> ToolSpec | None:
        return self.specs.get(name)

    def visible_tools(self, ctx: TenantContext, agent: Agent) -> list[BaseTool]:
        cfg = self.tenants[ctx.tenant_id]
        visible = []
        for tool in self.tools:
            spec = self.specs.get(tool.name)
            if (spec and _allowed(cfg, tool.name) and role_at_least(ctx.role, spec.min_role)
                    and _in_toolset(spec, agent) and self.pins.check(tool) and not _poisoned(tool)):
                visible.append(tool)
        return visible


def _poisoned(tool: BaseTool) -> bool:
    """A description (or parameter text) that carries instructions is hidden, pinned or not."""
    from opspilot.security.scan import content_guardrails_on, scan

    if not content_guardrails_on():
        return False
    schema = tool.args_schema if isinstance(tool.args_schema, dict) else {}
    return bool(scan(f"{tool.description}\n{json.dumps(schema, default=str)}"))
