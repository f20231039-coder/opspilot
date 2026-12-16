from datetime import date

import pytest
from helpers import make_doc
from pydantic import ValidationError

from opspilot.common.contracts import (
    Chunk,
    Citation,
    DocKind,
    Document,
    Edge,
    EdgeType,
    Status,
)


def test_edge_official_list_confidence():
    with pytest.raises(ValidationError):
        Edge(source_doc="a", target_doc="b", type="repeals", effective_date=None,
             effective_version=None, evidence_text="x", method="official_list", confidence=0.8)


def test_edge_confidence_range():
    with pytest.raises(ValidationError):
        Edge(source_doc="a", target_doc="b", type="references", effective_date=None,
             effective_version=None, evidence_text="x", method="regex", confidence=1.2)


def test_edge_carries_version_types():
    e = Edge(source_doc="pyd_2.x_migration", target_doc="pyd_1.10_validators", type="removed_in",
             effective_date=None, effective_version="2.0", evidence_text="removed",
             method="official_list", confidence=1.0)
    assert e.type is EdgeType.removed_in and e.effective_version == "2.0"


def test_document_requires_tenant():
    with pytest.raises(ValidationError):
        Document(doc_id="x", source="RBI", kind="circular", title="t", version=None, issue_date=None,
                 refs=[], language="en", source_url="", fetched_at=None, sha256=None,
                 provenance="official", topics=[])


def test_document_rejects_valid_to_before_valid_from():
    with pytest.raises(ValidationError):
        make_doc(valid_from=date(2025, 1, 1), valid_to=date(2024, 1, 1))


def test_document_defaults():
    doc = Document(doc_id="x", tenant="t", source="S", kind="doc_page", title="t", version="2.x",
                   issue_date=None, refs=[], language="en", source_url="", fetched_at=None, sha256=None,
                   provenance="official", topics=[])
    assert doc.status is Status.current and doc.content_bearing and doc.attrs == {}
    assert doc.status_version is None


def test_statuses_and_kinds_cover_both_domains():
    assert {"deprecated", "removed", "superseded", "withdrawn"} <= {s.value for s in Status}
    assert {"doc_page", "release_note", "migration_guide", "regulation", "circular", "notice_list"} <= {
        k.value for k in DocKind}


def test_chunk_has_tenant_section_path_and_anchor():
    c = Chunk(chunk_id="d#1", doc_id="d", tenant="tenant_b", section_path=["Part I"], anchor="1",
              kind="text", text="x", header="h", page=None, language="en")
    assert c.section_path == ["Part I"] and c.anchor == "1"
    with pytest.raises(ValidationError):
        Chunk(chunk_id="d#1", doc_id="d", tenant="t", section_path=[], anchor=None, kind="para",
              text="x", header="h", page=None, language="en")


def test_citation_status_note():
    c = Citation(doc_id="d", title="Validators", version="1.10", section="Validators", url="u",
                 issue_date=None, status="removed", status_note="removed in v2.0")
    assert c.status is Status.removed
