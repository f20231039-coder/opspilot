from collections.abc import Iterator

from opspilot.common.config import Settings
from opspilot.ingest.adapter import FetchContext, SourceAdapter
from opspilot.ingest.corpus import TenantStore
from opspilot.ingest.listing import CrawlReport


class FakeAdapter:
    name = "fake"
    tenant = "tenant_a"

    def fetch(self, ctx: FetchContext) -> CrawlReport:
        return CrawlReport(fetched=1)

    def documents(self, ctx: FetchContext) -> Iterator:
        return iter([])

    def edges(self, docs, parsed):
        return []


def test_fake_adapter_satisfies_protocol():
    assert isinstance(FakeAdapter(), SourceAdapter)


def test_fetch_context_exposes_tenant_store(tmp_path):
    ctx = FetchContext(data_dir=tmp_path, tenant="tenant_a", settings=Settings())
    assert isinstance(ctx.store, TenantStore)
    assert ctx.store.root == tmp_path / "tenant_a" and ctx.refresh is False
