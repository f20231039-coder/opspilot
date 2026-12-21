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
    extract_setting_changes,
    symbol_pages,
)
from opspilot.ingest.adapters.pydantic_docs.pages import MAJOR_VERSION, load_redirects, page_edges
from opspilot.ingest.adapters.pydantic_docs.release_notes import (
    Release,
    calendar_from,
    parse_history,
    release_doc_id,
    release_edges,
    release_note_documents,
    series_start,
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


def _renderer(checkout: Path):
    """API pages render from the checkout's own source first (the pinned tag), then from the installed
    companion packages (pydantic_core, pydantic_settings, pydantic_extra_types), by static analysis."""
    import sysconfig

    from opspilot.ingest.adapters.pydantic_docs.api_reference import ApiRenderer

    return ApiRenderer([checkout, Path(sysconfig.get_paths()["purelib"])])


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
                                     refresh=ctx.refresh, extra_dirs=self.sources.get("api_source_dirs"))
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

    def _latest(self, ctx: FetchContext) -> tuple[dict, Path] | None:
        checkouts = list(self._checkouts(ctx))
        return checkouts[-1] if checkouts else None  # versions are listed oldest -> newest

    def releases(self, ctx: FetchContext) -> list[Release]:
        """Releases from every checkout's HISTORY.md, newest checkout first on duplicates.

        Each branch only lists its own later patches (v2's file stops at 1.10.24; the 1.10
        branch has 1.10.25+), so one file alone misses releases."""
        merged: dict[str, Release] = {}
        for _, path in reversed(list(self._checkouts(ctx))):
            history = path / self.sources["history_file"]
            if history.exists():
                for release in parse_history(history.read_text(encoding="utf-8", errors="replace")):
                    merged.setdefault(release.version, release)
        return sorted(merged.values(), key=lambda r: r.date, reverse=True)

    def documents(self, ctx: FetchContext) -> Iterator[tuple[Document, ParsedDoc]]:
        fetched = {r.version_label: r.fetched_at for r in Manifest(ctx.store.manifest_path).records()}
        calendar = self.calendar(ctx)
        for version, path in self._checkouts(ctx):
            try:  # a page is valid from the start of its series (v2.0 for "2.x"), not from the pinned tag
                start = datetime.combine(calendar.resolve(series_start(version["label"])), datetime.min.time(), UTC)
            except ValueError:
                start = describe(path).committed_at
            yield from version_documents(
                path, tenant=self.tenant, label=version["label"], tag=version["tag"],
                web_url=self.sources["web_url"], docs_dir=self.sources["docs_dir"],
                migration_page=self.sources["migration_page"], committed_at=start,
                fetched_at=fetched.get(version["label"]), failures=ctx.failures, renderer=_renderer(path))
        latest = self._latest(ctx)
        if latest:
            yield from release_note_documents(self.releases(ctx), tenant=self.tenant,
                                              web_url=self.sources["web_url"], tag=latest[0]["tag"],
                                              history_file=self.sources["history_file"])

    # ---------- graph ----------
    def changes(self, ctx: FetchContext, docs: list[Document], parsed: dict[str, ParsedDoc]) -> list[ApiChange]:
        """API changes, plus config/Field setting changes when `setting_changes` is on (history notes only)."""
        api = self._api_changes(docs, parsed)
        if not self.sources.get("setting_changes", False):
            return api
        known = {(c.old_symbol, c.change) for c in api}
        settings = [c for g in self._guides(docs, parsed)
                    for c in extract_setting_changes(parsed[g.doc_id], doc_id=g.doc_id, tenant=self.tenant)
                    if (c.old_symbol, c.change) not in known]
        return [*api, *settings]

    @staticmethod
    def _guides(docs: list[Document], parsed: dict[str, ParsedDoc]) -> list[Document]:
        return [d for d in docs if d.kind is DocKind.migration_guide and d.doc_id in parsed]

    def _api_changes(self, docs: list[Document], parsed: dict[str, ParsedDoc]) -> list[ApiChange]:
        return [c for g in self._guides(docs, parsed)
                for c in extract_changes(parsed[g.doc_id], doc_id=g.doc_id, tenant=self.tenant)]

    def edges(self, ctx: FetchContext, docs: list[Document], parsed: dict[str, ParsedDoc]) -> list[RawEdge]:
        old_label = self.sources["versions"][0]["label"]  # the version the migration guide migrates from
        old_pages = symbol_pages(docs, parsed, version=old_label)
        all_pages: dict[str, list[str]] = {}
        for version in self.sources["versions"]:
            for name, ids in symbol_pages(docs, parsed, version=version["label"]).items():
                all_pages[name] = sorted({*all_pages.get(name, []), *ids})
        return [*self._page_edges(ctx, docs),
                *changes_to_edges(self._api_changes(docs, parsed), old_pages),  # settings: notes only
                *release_edges(self.releases(ctx), all_pages, docs=docs)]

    def _page_edges(self, ctx: FetchContext, docs: list[Document]) -> list[RawEdge]:
        labels = [v["label"] for v in self.sources["versions"]]
        latest = self._latest(ctx)
        if len(labels) < 2 or latest is None:
            return []
        pages = (DocKind.doc_page, DocKind.migration_guide)
        old = [d for d in docs if d.version == labels[0] and d.kind in pages]
        new = [d for d in docs if d.version == labels[-1] and d.kind in pages]
        ids = {d.doc_id for d in docs}
        guide = next((d.doc_id for d in new if d.kind is DocKind.migration_guide), None)
        removed_by = next((i for i in (release_doc_id(MAJOR_VERSION), guide) if i in ids), None)
        if removed_by is None:
            return []
        moves = {**load_redirects(latest[1] / "mkdocs.yml"), **(self.sources.get("page_moves") or {})}
        return page_edges(old, new, moves, removed_by=removed_by)

    def calendar(self, ctx: FetchContext) -> VersionCalendar:
        releases = self.releases(ctx)
        if releases:
            return calendar_from(releases, tenant=self.tenant)
        tags = {version["label"]: describe(path).committed_at.date() for version, path in self._checkouts(ctx)}
        return VersionCalendar(self.tenant, tags)  # no HISTORY.md: tag commit dates

    def naming(self, ctx: FetchContext) -> DefaultNaming:
        return DefaultNaming()
