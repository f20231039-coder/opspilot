"""The OpsPilot API.

    uv run uvicorn opspilot.api.app:create_app --factory --port 8000

Runtimes (MCP servers, tools, graph) open lazily, one per tenant, and stay open for the app's life.
"""

import asyncio
from collections.abc import Callable
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI

from opspilot.api.routes import approvals, documents, runs
from opspilot.api.runs import RunManager
from opspilot.common.contracts import Document
from opspilot.tenancy.context import TenantConfig, load_tenants


def create_app(*, manager: RunManager | None = None, tenants: dict[str, TenantConfig] | None = None,
               documents_for: Callable[[str], dict[str, Document]] | None = None,
               check_as_of: Callable[[str, str], None] | None = None) -> FastAPI:
    tenants = tenants or load_tenants()
    stack = AsyncExitStack()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await app.state.manager.recover(list(tenants))  # approvals pending before a restart stay decidable
        yield
        await app.state.manager.aclose()
        await stack.aclose()

    app = FastAPI(title="OpsPilot", lifespan=lifespan)
    app.state.tenants = tenants
    app.state.manager = manager or RunManager(_lazy_runtimes(stack))
    app.state.documents_for = documents_for or _stored_documents()
    app.state.check_as_of = check_as_of or _stored_as_of_check()
    for module in (runs, approvals, documents):
        app.include_router(module.router)

    @app.get("/health")
    async def health() -> dict:  # no user needed: the website only checks that the API answers
        return {"ok": True}
    return app


def _lazy_runtimes(stack: AsyncExitStack):  # pragma: no cover - opens the real index, models and connectors
    from opspilot.agents.runtime import open_runtime
    from opspilot.common.config import get_settings

    opened: dict = {}
    lock = asyncio.Lock()

    async def runtime_for(tenant: str):
        async with lock:
            if tenant not in opened:
                opened[tenant] = await open_runtime(stack, get_settings(), tenant)
            return opened[tenant]
    return runtime_for


def _stored_documents():  # pragma: no cover - reads the built corpus
    from functools import cache

    from opspilot.common.config import get_settings
    from opspilot.ingest.corpus import TenantStore

    @cache
    def documents_for(tenant: str) -> dict[str, Document]:
        return {d.doc_id: d for d in TenantStore(get_settings().data_dir, tenant).load_documents()}
    return documents_for


def _stored_as_of_check():  # pragma: no cover - reads the built version graphs
    """Raise AsOfError for an as_of the tenant's version calendar cannot resolve (checked before a run starts)."""
    from functools import cache

    from opspilot.common.config import get_settings
    from opspilot.ingest.corpus import TenantStore
    from opspilot.knowledge.asof import resolve_as_of
    from opspilot.knowledge.version_graph.graph import VersionGraph

    settings = get_settings()
    calendar = cache(lambda t: VersionGraph.load(TenantStore(settings.data_dir, t).graph_path).calendar)

    def check(tenant: str, raw: str) -> None:
        resolve_as_of(raw, calendar(tenant), earliest=None)
    return check
