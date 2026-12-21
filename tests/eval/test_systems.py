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


class AgentModel:
    """Answers the knowledge sub-graph's structured calls by schema; grades as told."""

    def __init__(self, grades=("sufficient",)):
        self.grades, self.calls = list(grades), []

    def with_structured_output(self, schema):
        model = self

        class Bound:
            def invoke(self, messages):
                model.calls.append(schema.__name__)
                if schema.__name__ == "Analysis":
                    return schema(query="full KYC PPI wallet due diligence", as_of_raw=None, filters={})
                if schema.__name__ == "Grade":
                    g = model.grades.pop(0) if len(model.grades) > 1 else model.grades[0]
                    return schema(grade=g, reason="r")
                if schema.__name__ == "Rewrite":
                    return schema(query="wallet due diligence")
                extra = {"coverage": "full"} if "coverage" in schema.model_fields else {"abstain": False}
                return schema(answer="See [E1].", cited=["E1"], **extra)
        return Bound()


def test_agentic_runs_the_corrective_loop_and_resolves_versions():
    from opspilot.eval.systems import AgenticSystem

    model = AgentModel(grades=("insufficient", "sufficient"))
    got = AgenticSystem(client(), FakeEmbedder(), model, resources(), reranker=None).answer(ITEM)
    assert got.cited_doc_ids == ["kyc_2025"] and "Rewrite" in model.calls
    assert got.evidence_doc_ids and got.evidence_doc_ids[0] == "kyc_2025"


def test_agentic_abstains_when_evidence_stays_insufficient():
    from opspilot.eval.systems import AgenticSystem

    got = AgenticSystem(client(), FakeEmbedder(), AgentModel(grades=("insufficient",)), resources(),
                        reranker=None).answer(ITEM)
    assert got.abstained and got.cited_doc_ids == []


def test_systems_record_the_ranked_evidence_documents():
    got = FullSystem(client(), FakeEmbedder(), FakeModel(), resources(), reranker=None).answer(ITEM)
    assert got.evidence_doc_ids == ["kyc_2025"]


def test_eval_runs_use_one_model_without_the_paid_fallback():
    from opspilot.common.config import ModelSettings, Settings
    from opspilot.eval.run_knowledge_eval import single_model

    s = Settings(models=ModelSettings(small="google_genai:s", strong="google_genai:g", fallback="bedrock_mantle:m"))
    assert single_model(s).models.fallback is None and single_model(s).models.small == "google_genai:s"
    assert s.models.fallback == "bedrock_mantle:m"  # the caller's settings are untouched


def test_full_system_can_require_verified_quotes():
    unverified = FullSystem(client(), FakeEmbedder(), FakeModel(), resources(), reranker=None, verify_quotes=True)
    assert unverified.answer(ITEM).abstained   # FakeModel cites E1 but quotes nothing
    assert not FullSystem(client(), FakeEmbedder(), FakeModel(), resources(), reranker=None).answer(ITEM).abstained


def test_quote_verification_setting_is_off_by_default():
    from opspilot.common.config import Settings

    assert Settings().retrieval.quote_verified is False


def test_eval_model_defaults_to_the_small_model_and_can_be_overridden():
    from opspilot.common.config import ModelSettings, Settings
    from opspilot.eval.run_knowledge_eval import eval_model_id

    s = Settings(models=ModelSettings(small="google_genai:s", strong="google_genai:g", fallback="bedrock_mantle:m"))
    assert eval_model_id(s, None) == "google_genai:s"
    assert eval_model_id(s, "fallback") == "bedrock_mantle:m"          # a role name
    assert eval_model_id(s, "bedrock_mantle:x") == "bedrock_mantle:x"  # or a model id
