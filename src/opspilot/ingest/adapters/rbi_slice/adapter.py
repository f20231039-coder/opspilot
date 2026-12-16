"""RBI payments directions as a source adapter (the regulations corpus of one tenant).

fetch     polite crawl of the payments Master Directions (+ previous versions), the
          must-have circulars, and RBI's official withdrawn-circulars list
documents HTML parse + metadata, deduplicated into versions, limited to the in-scope
          topics (KYC, PPI, payment aggregators) plus the must-have documents
edges     version history + official lists (repeal sections, withdrawn list, modification
          annexes) + regex text edges
"""

import json
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from opspilot.common.config import CrawlerSettings
from opspilot.common.contracts import Document
from opspilot.ingest.adapter import FetchContext
from opspilot.ingest.adapters.rbi_slice.crawler import crawl_rbi, decode_html, topic_of
from opspilot.ingest.adapters.rbi_slice.metadata import dedupe, extract_metadata
from opspilot.ingest.adapters.rbi_slice.naming import RbiNaming
from opspilot.ingest.adapters.rbi_slice.official_lists import (
    modification_annex_edges,
    repeal_section_edges,
    withdrawn_dor_edges,
)
from opspilot.ingest.adapters.rbi_slice.text_edges import text_edges
from opspilot.ingest.adapters.rbi_slice.versions import version_edges
from opspilot.ingest.corpus import TenantStore
from opspilot.ingest.listing import CrawlReport
from opspilot.ingest.manifest import Manifest
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.ingest.polite_session import HostNotAllowed, PoliteSession, RobotsDisallowed
from opspilot.ingest.sources import load_sources  # noqa: F401 - re-exported for callers
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.changes import ApiChange
from opspilot.knowledge.version_graph.raw_edges import RawEdge

NAME = "rbi_slice"
WITHDRAWN_DOR = "withdrawn_dor"


def _today() -> date:
    return datetime.now(UTC).date()


class RbiAdapter:
    name = NAME

    def __init__(self, tenant: str, sources: dict, *,
                 session_factory: Callable[[CrawlerSettings], PoliteSession] = PoliteSession,
                 today: Callable[[], date] = _today) -> None:
        self.tenant = tenant
        self.sources = sources
        self._session_factory = session_factory
        self._today = today

    # ---------- fetch ----------
    def fetch(self, ctx: FetchContext) -> CrawlReport:
        session = self._session_factory(ctx.settings.crawler)  # raises MissingContact first
        manifest = Manifest(ctx.store.manifest_path)
        report = crawl_rbi(session, manifest, self.sources, store=ctx.store, refresh=ctx.refresh)
        self._fetch_official_lists(session, ctx, report)
        return report

    def _list_path(self, store: TenantStore, name: str) -> Path:
        return store.raw_dir(NAME) / "official_lists" / f"{name}.html"

    def _fetch_official_lists(self, session: PoliteSession, ctx: FetchContext, report: CrawlReport) -> None:
        allowed = set(self.sources["allowed_hosts"])
        for name, url in self.sources.get("official_lists", {}).items():
            path = self._list_path(ctx.store, name)
            if path.exists() and not ctx.refresh:
                report.skipped += 1
                continue
            try:
                resp = session.get(url, allowed_hosts=allowed)
            except (httpx.HTTPError, RobotsDisallowed, HostNotAllowed) as e:
                report.failed.append((url, str(e)))
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(resp.content)
            path.with_suffix(".json").write_text(
                json.dumps({"url": url, "fetched_on": self._today().isoformat()}), encoding="utf-8")
            report.fetched += 1

    # ---------- documents ----------
    def in_scope(self, doc: Document) -> bool:
        topics = set(self.sources.get("in_scope_topics", []))
        must_have = set(self.sources.get("must_have", {}))
        return not topics or bool(topics & set(doc.topics)) or bool(must_have & set(doc.refs))

    def documents(self, ctx: FetchContext) -> Iterator[tuple[Document, ParsedDoc]]:
        from opspilot.ingest.adapters.rbi_slice.parse import parse_file
        from opspilot.ingest.parse.docling_parser import release_models

        topics = self.sources["topics"]
        parsed_by_sha: dict[str, ParsedDoc] = {}
        docs: list[Document] = []
        try:
            for rec in Manifest(ctx.store.manifest_path).records():
                try:
                    parsed = parse_file(ctx.store.resolve(rec.local_path))
                except FileNotFoundError:
                    ctx.failures.append({"url": rec.url, "title": rec.title, "reason": "missing_raw"})
                    continue
                except Exception as e:  # noqa: BLE001 - one bad file must not stop the run
                    ctx.failures.append({"url": rec.url, "title": rec.title,
                                         "reason": f"parse_error:{type(e).__name__}"})
                    continue
                if not parsed.ok:
                    ctx.failures.append({"url": rec.url, "title": rec.title, "reason": parsed.failure_reason})
                    continue
                parsed_by_sha[rec.sha256] = parsed
                docs.append(extract_metadata(parsed, rec, topic_of(rec.title, topics)))
        finally:
            release_models()
        for doc in dedupe(docs):
            if self.in_scope(doc):
                yield doc, parsed_by_sha[doc.sha256]

    # ---------- edges ----------
    def edges(self, ctx: FetchContext, docs: list[Document], parsed: dict[str, ParsedDoc]) -> list[RawEdge]:
        edges = list(version_edges(docs))
        withdrawn = self._list_path(ctx.store, WITHDRAWN_DOR)
        if withdrawn.exists():
            meta = json.loads(withdrawn.with_suffix(".json").read_text(encoding="utf-8"))
            edges += withdrawn_dor_edges(decode_html(withdrawn.read_bytes()), tenant=self.tenant,
                                         fetched=date.fromisoformat(meta["fetched_on"]))
        raw_by_sha = {r.sha256: ctx.store.resolve(r.local_path)
                      for r in Manifest(ctx.store.manifest_path).records()}
        for doc in docs:
            if doc.provenance == "metadata_only" or doc.doc_id not in parsed:
                continue
            raw = raw_by_sha.get(doc.sha256)
            if raw is not None and raw.exists():
                edges += repeal_section_edges(decode_html(raw.read_bytes()), doc)
            edges += modification_annex_edges(parsed[doc.doc_id], doc) + text_edges(parsed[doc.doc_id], doc)
        return edges

    def changes(self, ctx: FetchContext, docs: list[Document], parsed: dict[str, ParsedDoc]) -> list[ApiChange]:
        return []  # regulations have no API

    def calendar(self, ctx: FetchContext) -> VersionCalendar:
        # RBI versions are dated ("Updated as on ..."), and ISO dates resolve without labels.
        return VersionCalendar(self.tenant, {})

    def naming(self, ctx: FetchContext) -> RbiNaming:
        return RbiNaming()
