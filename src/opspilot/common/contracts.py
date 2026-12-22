"""Shared data contracts for every tenant and every source (domain-agnostic).

Adapters translate their sources into these types; the core never needs to know which
publisher or domain a document came from. Domain extras go in `Document.attrs`.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, model_validator


class DocKind(StrEnum):
    # software documentation
    doc_page = "doc_page"
    release_note = "release_note"
    migration_guide = "migration_guide"
    deprecation_notice = "deprecation_notice"
    # rules and policies
    regulation = "regulation"
    circular = "circular"
    amendment = "amendment"
    faq = "faq"
    notice_list = "notice_list"  # lists of other documents (e.g. withdrawn circulars); no content


class Status(StrEnum):
    current = "current"
    amended = "amended"
    deprecated = "deprecated"  # still valid, but scheduled for removal
    superseded = "superseded"
    removed = "removed"
    withdrawn = "withdrawn"


class EdgeType(StrEnum):
    supersedes = "supersedes"
    amends = "amends"
    repeals = "repeals"
    withdraws = "withdraws"
    deprecated_in = "deprecated_in"
    removed_in = "removed_in"
    replaced_by = "replaced_by"
    renamed_to = "renamed_to"
    addendum_to = "addendum_to"
    references = "references"


class EdgeMethod(StrEnum):
    official_list = "official_list"
    version_history = "version_history"
    regex = "regex"
    llm = "llm"
    numbering = "numbering"


Language = Literal["en", "hi", "mixed"]


class Document(BaseModel):
    """One version of one document of one tenant (docs/DATA.md §4)."""

    doc_id: str
    tenant: str
    source: str  # publisher display name, e.g. "Pydantic", "RBI"
    kind: DocKind
    title: str
    version: str | None  # version label ("1.10", "2.x") or ISO date of a dated revision
    issue_date: date | None
    refs: list[str]  # official reference numbers; refs[0] is the display reference
    language: Language
    source_url: str
    fetched_at: datetime | None
    sha256: str | None
    provenance: Literal["official", "metadata_only"]
    topics: list[str]
    content_bearing: bool = True  # False for lists/indexes that only point at other documents
    attrs: dict[str, str] = {}  # adapter-specific extras (e.g. RBI department)
    valid_from: date | None = None
    valid_to: date | None = None  # None = still valid (open interval)
    status: Status = Status.current
    status_version: str | None = None  # e.g. "2.0" for "deprecated in v2.0"

    @model_validator(mode="after")
    def _interval_ordered(self) -> "Document":
        if self.valid_from and self.valid_to and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must be after valid_from")
        return self


class Chunk(BaseModel):
    chunk_id: str  # f"{doc_id}#{anchor or section slug}" (+ "~n" when split)
    doc_id: str
    tenant: str
    section_path: list[str]  # heading path, e.g. ["Validators", "Field validators"]
    anchor: str | None  # numbered paragraph id or heading slug
    kind: Literal["text", "table", "code"]
    text: str
    header: str
    page: int | None
    language: Language
    context: str | None = None  # model-written context embedded with the chunk (contextual retrieval)


class Edge(BaseModel):
    """Version-graph edge: `source_doc` acts on `target_doc` (docs/ARCHITECTURE.md §4)."""

    source_doc: str
    target_doc: str
    type: EdgeType
    effective_date: date | None
    effective_version: str | None
    evidence_text: str
    method: EdgeMethod
    confidence: float

    @model_validator(mode="after")
    def _official_is_certain(self) -> "Edge":
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be in [0, 1]")
        if self.method is EdgeMethod.official_list and self.confidence != 1.0:
            raise ValueError("official_list edges are ground truth (confidence 1.0)")
        return self


class Citation(BaseModel):
    doc_id: str
    title: str
    version: str | None
    section: str | None
    url: str
    issue_date: date | None
    status: Status
    status_note: str | None  # e.g. "removed in v2.0", "superseded 2025-11-28"
