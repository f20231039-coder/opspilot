from datetime import date

import pytest
from helpers import FakeEmbedder, make_doc
from qdrant_client import QdrantClient

from opspilot.common.contracts import Chunk
from opspilot.knowledge.qdrant_store import index_chunks
from opspilot.knowledge.retriever import Filters, HybridRetriever, IndexNotBuilt

OLD = make_doc(doc_id="kyc_2016", issue_date=date(2016, 2, 25), valid_from=date(2016, 2, 25),
               valid_to=date(2025, 11, 28), status="superseded", topics=["kyc"])
NEW = make_doc(doc_id="kyc_2025", issue_date=date(2025, 11, 28), valid_from=date(2025, 11, 28),
               valid_to=None, topics=["kyc"])
FAQ = make_doc(doc_id="upi_faq_197", kind="faq", issue_date=date(2024, 1, 1), valid_from=date(2024, 1, 1),
               topics=["upi"])
PYD = make_doc(doc_id="pyd_2.x_concepts_validators", tenant="tenant_a", source="Pydantic", kind="doc_page",
               version="2.x", issue_date=date(2023, 6, 30), valid_from=date(2023, 6, 30), refs=[],
               topics=["concepts"])
PYD1 = make_doc(doc_id="pyd_1.10_usage_validators", tenant="tenant_a", source="Pydantic", kind="doc_page",
                version="1.10", issue_date=date(2022, 8, 30), valid_from=date(2022, 8, 30),
                valid_to=date(2023, 6, 30), status="superseded", refs=[], topics=["usage"])


def chunk(meta, para, text):
    return Chunk(chunk_id=f"{meta.doc_id}#{para}", doc_id=meta.doc_id, tenant=meta.tenant,
                 section_path=[], anchor=para, kind="text",
                 text=text, header=f"[{meta.source} | x | ¶{para} | {meta.issue_date}]", page=None,
                 language="en")


B_ITEMS = [
    (chunk(OLD, "16", "Full KYC PPI wallets require customer due diligence under the KYC Master Direction."), OLD),
    (chunk(NEW, "16", "Full KYC PPI wallets require customer due diligence under the KYC Directions 2025."), NEW),
    (chunk(FAQ, "1", "OC 197 Implementation of 10 settlement cycles for UPI."), FAQ),
    (chunk(FAQ, "2", "Settlement cycles for UPI transactions are revised for member banks."), FAQ),
]
A_ITEMS = [
    (chunk(PYD, "validators", "Full KYC wallets? No: field validators run after parsing settlement data."), PYD),
    (chunk(PYD1, "validators", "The validator decorator checks settlement cycles."), PYD1),
]


@pytest.fixture
def client():
    client = QdrantClient(":memory:")
    index_chunks(client, FakeEmbedder(), "tenant_b", B_ITEMS)
    index_chunks(client, FakeEmbedder(), "tenant_a", A_ITEMS)
    return client


@pytest.fixture
def retriever(client):
    return HybridRetriever(client, FakeEmbedder())


def ids(results):
    return [r.chunk.doc_id for r in results]


def search(retriever, query, **kw):
    kw.setdefault("tenant", "tenant_b")
    kw.setdefault("as_of", None)
    return retriever.search(query, **kw)


def test_filter_includes_open_interval(retriever):  # Review Focus 1
    assert "kyc_2025" in ids(search(retriever, "full KYC PPI wallet", as_of=date(2026, 12, 15)))


def test_filter_excludes_repealed_doc_at_as_of(retriever):
    after = ids(search(retriever, "full KYC PPI wallet", as_of=date(2025, 11, 28)))
    before = ids(search(retriever, "full KYC PPI wallet", as_of=date(2025, 11, 27)))
    assert "kyc_2016" not in after and "kyc_2025" in after
    assert "kyc_2016" in before and "kyc_2025" not in before


def test_include_superseded_returns_both(retriever):
    got = ids(search(retriever, "full KYC PPI wallet", as_of=date(2026, 1, 1), include_superseded=True))
    assert {"kyc_2016", "kyc_2025"} <= set(got)


def test_no_as_of_means_no_date_filter(retriever):
    assert {"kyc_2016", "kyc_2025"} <= set(ids(search(retriever, "full KYC PPI wallet")))


def test_doc_ids_restricts_results(retriever):
    assert set(ids(search(retriever, "full KYC PPI wallet", doc_ids=["kyc_2025"]))) == {"kyc_2025"}


def test_filters_by_kind_topic_and_version(retriever):
    assert set(ids(search(retriever, "settlement", filters=Filters(kinds=["faq"])))) == {"upi_faq_197"}
    assert "upi_faq_197" not in ids(search(retriever, "settlement", filters=Filters(topics=["kyc"])))
    got = search(retriever, "validator", tenant="tenant_a", filters=Filters(versions=["1.10"]))
    assert set(ids(got)) == {"pyd_1.10_usage_validators"}


def test_hybrid_finds_exact_identifier(retriever):
    top = search(retriever, "OC 197", k=4)[0]
    assert top.chunk.chunk_id == "upi_faq_197#1"


def test_k_limits_results_and_scores_descend(retriever):
    got = search(retriever, "settlement KYC", k=2)
    assert len(got) == 2 and got[0].score >= got[1].score


def test_search_never_crosses_tenants(retriever):
    for tenant, own in (("tenant_a", {"pyd_2.x_concepts_validators", "pyd_1.10_usage_validators"}),
                        ("tenant_b", {"kyc_2016", "kyc_2025", "upi_faq_197"})):
        got = search(retriever, "full KYC wallets settlement validators", tenant=tenant, k=10)
        assert got and set(ids(got)) <= own
        assert all(r.chunk.tenant == r.document.tenant == tenant for r in got)


def test_unindexed_tenant_explains(retriever):
    with pytest.raises(IndexNotBuilt, match="tenant_c"):
        search(retriever, "x", tenant="tenant_c")


class ReverseReranker:
    """Scores texts by how late a marker word appears: reverses the fused order on purpose."""

    def score(self, query, texts):
        return [-i for i, _ in enumerate(texts)][::-1]


def test_reranker_reorders(client):
    plain = HybridRetriever(client, FakeEmbedder()).search("settlement UPI KYC", tenant="tenant_b", as_of=None, k=4)
    reranked = HybridRetriever(client, FakeEmbedder(), ReverseReranker()).search(
        "settlement UPI KYC", tenant="tenant_b", as_of=None, k=4)
    assert ids(reranked) == ids(plain)[::-1]
