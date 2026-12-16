"""Pydantic docs (v1.10 and v2) as the versioned-docs source of a tenant.

fetch     shallow sparse clone of each pinned tag into raw/pydantic_docs/<label>/
documents one Document per docs page per version (doc_id pyd_<label>_<page>)
edges     migration guide, release notes and page-to-page version edges (K2-K4)
calendar  version label -> release date
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from opspilot.common.contracts import DocKind, Document
from opspilot.ingest.adapter import FetchContext
from opspilot.ingest.adapters.pydantic_docs.documents import version_documents
from opspilot.ingest.adapters.pydantic_docs.fetch import GitError, clone_tag, describe
from opspilot.ingest.adapters.pydantic_docs.migration import (
    changes_to_edges,
    extract_changes,
    symbol_pages,
)
from opspilot.ingest.corpus import TenantStore
from opspilot.ingest.listing import CrawlReport
from opspilot.ingest.manifest import FetchRecord, Manifest
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.changes import ApiChange
from opspilot.knowledge.version_graph.graph import DefaultNaming
from opspilot.knowledge.version_graph.raw_edges import RawEdge

NAME = "pydantic_docs"


class PydanticDocsAdapter:
    name = NAME

    def __init__(self, tenant: str, sources: dict) -> None:
        self.tenant = tenant
        self.sources = sources

    # ---------- fetch ----------
    def checkout_dir(self, store: TenantStore, label: str) -> Path:
        return store.raw_dir(NAME) / label

    def fetch(self, ctx: FetchContext) -> CrawlReport:
        report = CrawlReport()
        manifest = Manifest(ctx.store.manifest_path)
        for version in self.sources["versions"]:
            label, tag = version["label"], version["tag"]
            dest = self.checkout_dir(ctx.store, label)
            try:
                checkout = clone_tag(self.sources["repo"], tag, dest, docs_dir=self.sources["docs_dir"],
                                     refresh=ctx.refresh)
            except GitError as e:
                report.failed.append((f"{self.sources['repo']}@{tag}", str(e)))
                continue
            if checkout is None:
                report.skipped += 1
                continue
            url = f"{self.sources['repo']}@{tag}"
            added = manifest.add(FetchRecord(
                url=url, final_url=url, fetched_at=datetime.now(UTC), sha256=checkout.commit,
                content_type="git", local_path=ctx.store.relative(dest), tenant=self.tenant, adapter=NAME,
                source_page=self.sources["repo"], provenance="official", http_status=200,
                title=f"Pydantic {label} docs ({tag})", version_label=label,
            ))
            report.fetched += 1 if added else 0
            report.skipped += 0 if added else 1
        manifest.save()
        return report

    # ---------- documents ----------
    def _checkouts(self, ctx: FetchContext) -> Iterator[tuple[dict, Path]]:
        for version in self.sources["versions"]:
            path = self.checkout_dir(ctx.store, version["label"])
            if (path / ".git").exists():
                yield version, path

    def documents(self, ctx: FetchContext) -> Iterator[tuple[Document, ParsedDoc]]:
        fetched = {r.version_label: r.fetched_at for r in Manifest(ctx.store.manifest_path).records()}
        for version, path in self._checkouts(ctx):
            yield from version_documents(
                path, tenant=self.tenant, label=version["label"], tag=version["tag"],
                web_url=self.sources["web_url"], docs_dir=self.sources["docs_dir"],
                migration_page=self.sources["migration_page"], committed_at=describe(path).committed_at,
                fetched_at=fetched.get(version["label"]), failures=ctx.failures)

    # ---------- graph ----------
    def changes(self, ctx: FetchContext, docs: list[Document], parsed: dict[str, ParsedDoc]) -> list[ApiChange]:
        guides = [d for d in docs if d.kind is DocKind.migration_guide and d.doc_id in parsed]
        return [c for g in guides for c in extract_changes(parsed[g.doc_id], doc_id=g.doc_id, tenant=self.tenant)]

    def edges(self, ctx: FetchContext, docs: list[Document], parsed: dict[str, ParsedDoc]) -> list[RawEdge]:
        old_label = self.sources["versions"][0]["label"]  # the version the migration guide migrates from
        pages = symbol_pages(docs, parsed, version=old_label)
        return changes_to_edges(self.changes(ctx, docs, parsed), pages)

    def calendar(self, ctx: FetchContext) -> VersionCalendar:
        releases = {version["label"]: describe(path).committed_at.date() for version, path in self._checkouts(ctx)}
        return VersionCalendar(self.tenant, releases)

    def naming(self, ctx: FetchContext) -> DefaultNaming:
        return DefaultNaming()
