"""What every source adapter provides. Adapters own all source/domain knowledge."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from opspilot.common.config import Settings
from opspilot.common.contracts import Document
from opspilot.ingest.corpus import TenantStore
from opspilot.ingest.listing import CrawlReport
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.knowledge.version_graph.raw_edges import RawEdge


@dataclass(frozen=True)
class FetchContext:
    data_dir: Path
    tenant: str
    settings: Settings
    refresh: bool = False

    @property
    def store(self) -> TenantStore:
        return TenantStore(self.data_dir, self.tenant)


@runtime_checkable
class SourceAdapter(Protocol):
    name: str
    tenant: str

    def fetch(self, ctx: FetchContext) -> CrawlReport:
        """Download (politely, resumably) into ctx.store.raw_dir(self.name)."""
        ...

    def documents(self, ctx: FetchContext) -> Iterator[tuple[Document, ParsedDoc]]:
        """Parse what was fetched into documents with their blocks."""
        ...

    def edges(self, docs: list[Document], parsed: dict[str, ParsedDoc]) -> list[RawEdge]:
        """Version-graph edges this source states (official lists first)."""
        ...
