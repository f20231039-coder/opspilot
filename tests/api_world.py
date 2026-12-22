"""An in-process API over the offline agent world (tests/agent_world.py), driven with httpx."""

import json
from contextlib import AsyncExitStack, asynccontextmanager

import httpx
from agent_world import open_world
from helpers import make_doc

from opspilot.api.app import create_app
from opspilot.api.runs import RunManager


def sse_events(text: str) -> list[dict]:
    """Parse an SSE body into [{'id', 'event', 'data'}]."""
    out, cur = [], {}
    for line in text.replace("\r\n", "\n").split("\n"):
        if not line:
            if cur:
                out.append(cur)
            cur = {}
        elif line.startswith(":"):
            continue
        else:
            key, _, value = line.partition(":")
            value = value.removeprefix(" ")
            cur[key] = json.loads(value) if key == "data" else value
    if cur:
        out.append(cur)
    return out


DOCS = {"tenant_a": {"pyd_2.x_index": make_doc(doc_id="pyd_2.x_index", tenant="tenant_a", title="Pydantic")},
        "tenant_b": {"rbi_2025-26_101": make_doc(doc_id="rbi_2025-26_101", tenant="tenant_b", title="KYC")}}


@asynccontextmanager
async def api(tmp_path, limiter=None):
    async with AsyncExitStack() as stack:
        runtimes = {}
        for tenant in ("tenant_a", "tenant_b"):
            (tmp_path / tenant).mkdir(exist_ok=True)
            runtimes[tenant], _, _ = await open_world(stack, tmp_path / tenant, tenant)
        tenants = runtimes["tenant_a"].tenants | {"tenant_b": runtimes["tenant_b"].tenants["tenant_b"]}

        async def runtime_for(tenant):
            return runtimes[tenant]

        manager = RunManager(runtime_for)
        app = create_app(manager=manager, tenants=tenants, documents_for=lambda t: DOCS.get(t, {}), limiter=limiter)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api") as client:
            yield client, manager, runtimes
        await manager.aclose()


def as_user(user):
    return {"X-Demo-User": user}
