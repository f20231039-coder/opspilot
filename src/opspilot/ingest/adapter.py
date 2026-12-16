"""What every source adapter provides. Adapters own all source/domain knowledge."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

from opspilot.common.config import Settings
from opspilot.common.contracts import Document
from opspilot.ingest.corpus import TenantStore
from opspilot.ingest.listing import CrawlReport
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.changes import ApiChange
from opspilot.knowledge.version_graph.graph import TargetNaming
from opspilot.knowledge.version_graph.raw_edges import RawEdge


@dataclass(frozen=True)
class FetchContext:
    data_dir: Path
    tenant: str
    settings: Settings
    refresh: bool = False
    failures: list[dict] = field(default_factory=list)  # {"url", "title", "reason"} per unusable file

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
        """Parse what was fetched into in-scope documents with their blocks; failures go to ctx.failures."""
        ...

    def edges(self, ctx: FetchContext, docs: list[Document], parsed: dict[str, ParsedDoc]) -> list[RawEdge]:
        """Version-graph edges this source states (official lists first). ctx gives the raw files."""
        ...

    def changes(self, ctx: FetchContext, docs: list[Document], parsed: dict[str, ParsedDoc]) -> list[ApiChange]:
        """API changes between versions this source states (empty for sources without APIs)."""
        ...

    def calendar(self, ctx: FetchContext) -> VersionCalendar:
        """Release labels -> dates for this source (from fetched data; empty for date-only sources)."""
        ...

    def naming(self, ctx: FetchContext) -> TargetNaming:
        """How this source names and finds documents known only by reference."""
        ...
