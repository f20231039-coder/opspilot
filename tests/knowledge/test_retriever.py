from datetime import date

import pytest
from helpers import FakeEmbedder, make_doc
from qdrant_client import QdrantClient

# Written ahead of the code: skipped until the Week 2 index is implemented.
pytest.importorskip("opspilot.knowledge.retriever", reason="hybrid index not implemented yet (Week 2)")
from opspilot.knowledge.qdrant_store import index_chunks
from opspilot.knowledge.retriever import Filters, HybridRetriever

from opspilot.common.contracts import Chunk

OLD = make_doc(doc_id="kyc_2016", issue_date=date(2016, 2, 25), valid_from=date(2016, 2, 25),
                valid_to=date(2025, 11, 28), status="superseded", topics=["kyc"])
NEW = make_doc(doc_id="kyc_2025", issue_date=date(2025, 11, 28), valid_from=date(2025, 11, 28),
                valid_to=None, topics=["kyc"])
OC = make_doc(doc_id="npci_upi_oc_197", source="NPCI", kind="circular", issue_date=date(2024, 1, 1),
               valid_from=date(2024, 1, 1), topics=["upi"])


def chunk(meta, para, text):
    return Chunk(chunk_id=f"{meta.doc_id}#{para}", doc_id=meta.doc_id, tenant=meta.tenant,
                 section_path=[], anchor=para, kind="text",
                 text=text, header=f"[{meta.source} | x | ¶{para} | {meta.issue_date}]", page=None,
                 language="en")


ITEMS = [
    (chunk(OLD, "16", "Full KYC PPI wallets require customer due diligence under the KYC Master Direction."), OLD),
    (chunk(NEW, "16", "Full KYC PPI wallets require customer due diligence under the KYC Directions 2025."), NEW),
    (chunk(OC, "1", "OC 197 Implementation of 10 settlement cycles for UPI."), OC),
    (chunk(OC, "2", "Settlement cycles for UPI transactions are revised for member banks."), OC),
]


@pytest.fixture
def retriever():
    client = QdrantClient(":memory:")
    embedder = FakeEmbedder()
    index_chunks(client, embedder, ITEMS)
    return HybridRetriever(client, embedder)


def ids(results):
    return [r.chunk.doc_id for r in results]


def test_filter_includes_open_interval(retriever):  # Review Focus 1
    assert "kyc_2025" in ids(retriever.search("full KYC PPI wallet", as_of=date(2026, 12, 15)))


def test_filter_excludes_repealed_doc_at_as_of(retriever):
    after = ids(retriever.search("full KYC PPI wallet", as_of=date(2025, 11, 28)))
    before = ids(retriever.search("full KYC PPI wallet", as_of=date(2025, 11, 27)))
    assert "kyc_2016" not in after and "kyc_2025" in after
    assert "kyc_2016" in before and "kyc_2025" not in before


def test_include_superseded_returns_both(retriever):
    got = ids(retriever.search("full KYC PPI wallet", as_of=date(2026, 1, 1), include_superseded=True))
    assert {"kyc_2016", "kyc_2025"} <= set(got)


def test_no_as_of_means_no_date_filter(retriever):
    assert {"kyc_2016", "kyc_2025"} <= set(ids(retriever.search("full KYC PPI wallet", as_of=None)))


def test_doc_ids_restricts_results(retriever):
    got = retriever.search("full KYC PPI wallet", as_of=None, doc_ids=["kyc_2025"])
    assert set(ids(got)) == {"kyc_2025"}


def test_filters_by_issuer_and_topic(retriever):
    assert set(ids(retriever.search("settlement", as_of=None, filters=Filters(issuer="NPCI")))) == {"npci_upi_oc_197"}
    assert "npci_upi_oc_197" not in ids(retriever.search("settlement", as_of=None, filters=Filters(topics=["kyc"])))


def test_hybrid_finds_exact_identifier(retriever):
    top = retriever.search("OC 197", as_of=None, k=4)[0]
    assert top.chunk.chunk_id == "npci_upi_oc_197#1"


def test_upsert_is_idempotent():
    client = QdrantClient(":memory:")
    index_chunks(client, FakeEmbedder(), ITEMS)
    index_chunks(client, FakeEmbedder(), ITEMS)
    assert client.count("chunks").count == len(ITEMS)


@pytest.mark.slow
def test_bge_m3_encodes_dense_1024_and_sparse():
    from opspilot.knowledge.embed import BGEM3Embedder

    [(dense, sparse)] = BGEM3Embedder().encode(["Full-KYC PPI wallet requirements"])
    assert len(dense) == 1024 and sparse and all(isinstance(k, int) for k in sparse)
