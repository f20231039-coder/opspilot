from datetime import date

from helpers import FakeEmbedder, make_doc
from qdrant_client import QdrantClient

from opspilot.common.contracts import Chunk
from opspilot.eval.golden import GoldenItem
from opspilot.eval.systems import FullSystem, GraphOracle, HybridSystem, NaiveSystem
from opspilot.knowledge.qdrant_store import index_chunks
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.changes import ChangeIndex
from opspilot.knowledge.version_graph.graph import VersionGraph
from opspilot.knowledge.version_graph.raw_edges import RawEdge

OLD = make_doc(doc_id="kyc_2016", issue_date=date(2016, 2, 25), topics=["kyc"], title="KYC 2016")
NEW = make_doc(doc_id="kyc_2025", issue_date=date(2025, 11, 28), topics=["kyc"], title="KYC 2025")
GRAPH = VersionGraph.build([OLD, NEW], [RawEdge(
    tenant="tenant_b", source_doc="kyc_2025", type="supersedes", target_doc="kyc_2016",
    effective_date=date(2025, 11, 28), evidence_text="x", method="official_list", confidence=1.0)],
    VersionCalendar("tenant_b", {}))


def chunk(d, text):
    return Chunk(chunk_id=f"{d.doc_id}#1", doc_id=d.doc_id, tenant="tenant_b", section_path=["S"], anchor="1",
                 kind="text", text=text, header="h", page=None, language="en")


class FakeModel:
    def with_structured_output(self, schema):
        self.schema = schema
        return self

    def invoke(self, messages):
        return self.schema(answer="See [E1].", cited=["E1"], abstain=False)


def client():
    c = QdrantClient(":memory:")
    index_chunks(c, FakeEmbedder(), "tenant_b", [
        (chunk(GRAPH.document("kyc_2016"), "Full KYC PPI wallet due diligence rules, full KYC PPI wallet."),
         GRAPH.document("kyc_2016")),
        (chunk(GRAPH.document("kyc_2025"), "Due diligence for wallets."), GRAPH.document("kyc_2025"))])
    return c


ITEM = GoldenItem(id="b-1", tenant="tenant_b", question="full KYC PPI wallet due diligence?", as_of="2026-01-01",
                  gold_answer="a", gold_doc_ids=["kyc_2025"], gold_versions=[], category="trap", notes="")


def resources():
    return {"tenant_b": {"graph": GRAPH, "changes": ChangeIndex([])}}


def test_naive_ignores_dates_and_cites_the_closest_text():
    got = NaiveSystem(client(), FakeEmbedder(), FakeModel()).answer(ITEM)
    assert got.cited_doc_ids == ["kyc_2016"] and not got.abstained


def test_hybrid_has_no_validity_filter():
    got = HybridSystem(client(), FakeEmbedder(), FakeModel(), reranker=None).answer(ITEM)
    assert got.cited_doc_ids == ["kyc_2016"]


def test_full_resolves_to_the_valid_version():
    got = FullSystem(client(), FakeEmbedder(), FakeModel(), resources(), reranker=None).answer(ITEM)
    assert got.cited_doc_ids == ["kyc_2025"]


def test_graph_oracle():
    oracle = GraphOracle({"tenant_b": GRAPH})
    assert not oracle.is_valid("tenant_b", "kyc_2016", date(2026, 1, 1))
    assert oracle.is_valid("tenant_b", "unknown_doc", date(2026, 1, 1))
    assert oracle.replacements("tenant_b", "kyc_2016", date(2026, 1, 1)) == ["kyc_2025"]


def test_systems_take_the_candidate_count_from_the_caller():
    from opspilot.eval.systems import FullSystem, HybridSystem

    assert HybridSystem(None, None, None, reranker=None, candidates=20).retriever.candidates == 20
    assert FullSystem(None, None, None, {}, reranker=None, candidates=20).retriever.candidates == 20
