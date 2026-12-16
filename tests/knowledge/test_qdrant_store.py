from datetime import date

import pytest
from helpers import FakeEmbedder, make_doc
from qdrant_client import QdrantClient

from opspilot.common.config import Settings
from opspilot.common.contracts import Chunk
from opspilot.knowledge.qdrant_store import (
    OPEN_ORDINAL,
    collection_for,
    delete_tenant,
    index_chunks,
    open_client,
    point_id,
)

OLD = make_doc(doc_id="kyc_2016", issue_date=date(2016, 2, 25), valid_from=date(2016, 2, 25),
               valid_to=date(2025, 11, 28), status="superseded", topics=["kyc"])
NEW = make_doc(doc_id="kyc_2025", issue_date=date(2025, 11, 28), valid_from=date(2025, 11, 28), topics=["kyc"])
PYD = make_doc(doc_id="pyd_2.x_index", tenant="tenant_a", source="Pydantic", kind="doc_page", version="2.x",
               issue_date=date(2023, 6, 30), valid_from=date(2023, 6, 30), refs=[], topics=["overview"])


def chunk(doc, anchor, text, kind="text"):
    return Chunk(chunk_id=f"{doc.doc_id}#{anchor}", doc_id=doc.doc_id, tenant=doc.tenant, section_path=["S"],
                 anchor=anchor, kind=kind, text=text, header=f"[{doc.source} | {doc.title}]", page=None,
                 language="en")


B_ITEMS = [(chunk(OLD, "16", "Full KYC PPI wallets need due diligence."), OLD),
           (chunk(NEW, "16", "Full KYC PPI wallets need due diligence (2025)."), NEW)]
A_ITEMS = [(chunk(PYD, "pydantic", "Pydantic is fast."), PYD)]


def count(client, tenant):
    return client.count(collection_for(tenant)).count


def test_upsert_is_idempotent():
    client = QdrantClient(":memory:")
    assert index_chunks(client, FakeEmbedder(), "tenant_b", B_ITEMS) == 2
    index_chunks(client, FakeEmbedder(), "tenant_b", B_ITEMS)
    assert count(client, "tenant_b") == 2


def test_collections_are_per_tenant():
    client = QdrantClient(":memory:")
    index_chunks(client, FakeEmbedder(), "tenant_a", A_ITEMS)
    index_chunks(client, FakeEmbedder(), "tenant_b", B_ITEMS)
    assert collection_for("tenant_a") == "kb_tenant_a"
    assert (count(client, "tenant_a"), count(client, "tenant_b")) == (1, 2)
    delete_tenant(client, "tenant_b")
    assert not client.collection_exists("kb_tenant_b") and count(client, "tenant_a") == 1
    delete_tenant(client, "tenant_b")  # deleting twice is fine


def test_items_of_another_tenant_are_refused():
    client = QdrantClient(":memory:")
    with pytest.raises(ValueError, match="tenant_b.*tenant_a"):
        index_chunks(client, FakeEmbedder(), "tenant_a", B_ITEMS)
    assert not client.collection_exists("kb_tenant_a")


def test_payload_ordinals_and_filter_fields():
    client = QdrantClient(":memory:")
    index_chunks(client, FakeEmbedder(), "tenant_b", B_ITEMS)
    points = {p.payload["chunk"]["doc_id"]: p.payload
              for p in client.scroll(collection_for("tenant_b"), limit=10, with_payload=True)[0]}
    old, new = points["kyc_2016"], points["kyc_2025"]
    assert (old["valid_from_ord"], old["valid_to_ord"]) == (date(2016, 2, 25).toordinal(),
                                                             date(2025, 11, 28).toordinal())
    assert new["valid_to_ord"] == OPEN_ORDINAL == 999999
    assert (old["status"], old["doc_kind"], old["kind"], old["topics"]) == ("superseded", "circular", "text", ["kyc"])
    assert old["tenant"] == new["tenant"] == "tenant_b"
    assert new["document"]["doc_id"] == "kyc_2025" and new["chunk"]["text"].startswith("Full KYC")


def test_point_ids_are_deterministic_and_tenant_scoped():
    assert point_id("tenant_a", "x#1") == point_id("tenant_a", "x#1") != point_id("tenant_b", "x#1")


def test_open_client_embedded_or_url(tmp_path):
    client = open_client(Settings(data_dir=tmp_path, qdrant_path=tmp_path / "q"))
    assert (tmp_path / "q").exists()
    client.close()


@pytest.mark.slow
def test_bge_m3_encodes_dense_1024_and_sparse():
    from opspilot.knowledge.embed import BGEM3Embedder

    embedder = BGEM3Embedder()
    [(dense, sparse)] = embedder.encode(["Full-KYC PPI wallet requirements"])
    assert embedder.dim == len(dense) == 1024 and sparse and all(isinstance(k, int) for k in sparse)
