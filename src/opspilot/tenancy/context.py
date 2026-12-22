"""Tenant configuration (configs/tenants.yaml) and the TenantContext every layer receives.

TenantContext is built once per request from the signed-in (demo) user and passed down to
every node and tool; tools never take a tenant id from model output (docs/ARCHITECTURE.md §6).
"""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

TENANTS_FILE = Path("configs/tenants.yaml")
Role = Literal["viewer", "operator", "approver", "admin"]
ROLE_ORDER: tuple[Role, ...] = ("viewer", "operator", "approver", "admin")


def role_at_least(role: Role, minimum: Role) -> bool:
    return ROLE_ORDER.index(role) >= ROLE_ORDER.index(minimum)


class UnknownUser(LookupError):
    pass


class UnknownTenant(LookupError):
    pass


class DemoUser(BaseModel):
    user_id: str
    role: Role


class TenantConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    display_name: str
    adapters: list[str] = Field(max_length=1)  # v1: one document source per tenant
    db_path: Path
    collection: str
    demo_users: list[DemoUser]
    allowed_tools: list[str]
    sql_tables: list[str] = []  # tables model-written SQL may read (company-data server)
    scope: str = ""  # what the knowledge base covers, in one line (triage uses it to tell in-scope from not)


class TenantContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    tenant_id: str
    user_id: str
    role: Role
    config: TenantConfig


def load_tenants(path: Path = TENANTS_FILE) -> dict[str, TenantConfig]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    tenants: dict[str, TenantConfig] = {}
    owner: dict[str, str] = {}
    for key, value in raw.items():
        cfg = TenantConfig.model_validate(value)
        if cfg.name != key:
            raise ValueError(f"tenant key {key!r} does not match its name {cfg.name!r}")
        for user in cfg.demo_users:
            if user.user_id in owner:
                raise ValueError(f"user {user.user_id!r} is in both {owner[user.user_id]} and {key}")
            owner[user.user_id] = key
        tenants[key] = cfg
    return tenants


def get_tenant(tenants: dict[str, TenantConfig], name: str) -> TenantConfig:
    if name not in tenants:
        raise UnknownTenant(f"unknown tenant {name!r}; known: {', '.join(sorted(tenants)) or 'none'}")
    return tenants[name]


def context_for(user_id: str, tenants: dict[str, TenantConfig]) -> TenantContext:
    for cfg in tenants.values():
        for user in cfg.demo_users:
            if user.user_id == user_id:
                return TenantContext(tenant_id=cfg.name, user_id=user_id, role=user.role, config=cfg)
    raise UnknownUser(f"unknown user {user_id!r}")
