from helpers import make_doc

from opspilot.ingest.corpus import TenantStore
from opspilot.ingest.parse.blocks import Block, ParsedDoc


def parsed_doc() -> ParsedDoc:
    return ParsedDoc(source_sha256="s", title="t", ok=True, failure_reason=None, used_ocr=False,
                     blocks=[Block(kind="text", text="1. Hi", level=None, section_path=["Intro"], anchor="1",
                                   page=None, language="en")])


def test_documents_round_trip(tmp_path):
    store = TenantStore(tmp_path, "tenant_b")
    docs = [make_doc(), make_doc(doc_id="rbi_2025-26_100", topics=[])]
    store.save_documents(docs)
    assert store.load_documents() == docs


def test_parsed_round_trip_with_version_ids(tmp_path):
    store = TenantStore(tmp_path, "tenant_b")
    store.save_parsed("rbi_dpss_2025-26_141@2025-09-15", parsed_doc())  # '@' is safe on Windows
    assert store.load_parsed("rbi_dpss_2025-26_141@2025-09-15") == parsed_doc()


def test_load_documents_missing_is_empty(tmp_path):
    assert TenantStore(tmp_path, "tenant_a").load_documents() == []


def test_paths_are_tenant_scoped(tmp_path):
    a, b = TenantStore(tmp_path, "tenant_a"), TenantStore(tmp_path, "tenant_b")
    for path_a, path_b in [(a.manifest_path, b.manifest_path), (a.documents_path, b.documents_path),
                           (a.parsed_dir, b.parsed_dir), (a.raw_dir("x"), b.raw_dir("x"))]:
        assert path_a != path_b
        assert path_a.is_relative_to(tmp_path / "tenant_a") and path_b.is_relative_to(tmp_path / "tenant_b")
    a.save_documents([make_doc(tenant="tenant_a")])
    assert b.load_documents() == []


def test_raw_dir_is_per_adapter(tmp_path):
    store = TenantStore(tmp_path, "tenant_a")
    assert store.raw_dir("pydantic_docs") == tmp_path / "tenant_a" / "raw" / "pydantic_docs"


def test_local_paths_resolve_against_tenant_root(tmp_path):
    store = TenantStore(tmp_path, "tenant_b")
    assert store.resolve("raw/rbi_slice/abc.html") == tmp_path / "tenant_b" / "raw" / "rbi_slice" / "abc.html"


def test_chunks_round_trip(tmp_path):
    from opspilot.common.contracts import Chunk

    store = TenantStore(tmp_path, "tenant_b")
    chunks = [Chunk(chunk_id="d#1", doc_id="d", tenant="tenant_b", section_path=["A"], anchor="1",
                    kind="text", text="x", header="h", page=None, language="en")]
    store.save_chunks(chunks)
    assert store.load_chunks() == chunks
    assert TenantStore(tmp_path, "tenant_a").load_chunks() == []
