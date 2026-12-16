"""Shared data contracts used by every subsystem (see plan: Shared contracts)."""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, model_validator


class Issuer(StrEnum):
    RBI = "RBI"
    NPCI = "NPCI"


class DocType(StrEnum):
    master_direction = "master_direction"
    circular = "circular"
    amendment = "amendment"
    faq = "faq"
    npci_oc = "npci_oc"
    npci_addendum = "npci_addendum"
    withdrawal_list = "withdrawal_list"


class Status(StrEnum):
    current = "current"
    amended = "amended"
    superseded = "superseded"
    withdrawn = "withdrawn"


class EdgeType(StrEnum):
    amends = "amends"
    repeals = "repeals"
    withdraws = "withdraws"
    supersedes = "supersedes"
    addendum_to = "addendum_to"
    references = "references"


class EdgeMethod(StrEnum):
    official_list = "official_list"
    regex = "regex"
    llm = "llm"
    numbering = "numbering"


Language = Literal["en", "hi", "mixed"]


class DocMeta(BaseModel):
    """Document metadata (DATA.md §3)."""

    doc_id: str
    issuer: Issuer
    doc_type: DocType
    ref_numbers: list[str]  # ref_numbers[0] is the display reference
    issue_date: date | None
    department: str | None
    addressees: list[str]
    subject: str
    language: Language
    source_url: str
    fetched_at: datetime | None
    sha256: str | None
    provenance: Literal["official", "wayback", "metadata_only"]
    topics: list[str]
    version_date: date | None = None  # 'Updated as on' date of this version, if known
    valid_from: date | None = None
    valid_to: date | None = None  # None = still valid (open interval)
    status: Status = Status.current

    @model_validator(mode="after")
    def _interval_ordered(self) -> "DocMeta":
        if self.valid_from and self.valid_to and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must be after valid_from")
        return self


class Chunk(BaseModel):
    chunk_id: str  # f"{doc_id}#{para_id}" (+ "~n" if split)
    doc_id: str
    para_id: str | None
    kind: Literal["para", "table", "annex_row"]
    text: str
    header: str  # "[RBI | Master Directions on PPIs | ¶6.1 | 2021-08-27]"
    page: int | None
    language: Language


class Edge(BaseModel):
    """Amendment-graph edge (ARCHITECTURE.md §5). source acts on target."""

    source_doc: str
    target_doc: str
    type: EdgeType
    effective_date: date | None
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
    ref_number: str
    issue_date: date
    para_id: str | None
    url: str
    status: Status
    status_date: date | None  # e.g. the date it was superseded
