"""The three knowledge systems the ablation compares, and a graph-backed version oracle.

naive   dense top-5 -> answer; no dates, no graph (baseline/naive_rag.py)
hybrid  dense + sparse, RRF (+ rerank when configured) -> answer; no validity filter, no version resolution
full    hybrid + validity filter at as_of + version resolution and history notes (K7 + K8)
"""

from datetime import date

from opspilot.baseline.naive_rag import dense_search
from opspilot.eval.golden import GoldenItem
from opspilot.eval.run_knowledge_eval import SystemAnswer
from opspilot.knowledge.answer import compose_answer
from opspilot.knowledge.asof import resolve_as_of
from opspilot.knowledge.resolve import ResolvedEvidence, resolve_versions, wants_history
from opspilot.knowledge.retriever import HybridRetriever
from opspilot.knowledge.version_graph.graph import VersionGraph

KEEP = 5


def _evidence_ids(evidence: ResolvedEvidence | None) -> list[str]:
    return list(dict.fromkeys(r.document.doc_id for r in evidence.chunks)) if evidence else []


def _answer(question: str, evidence: ResolvedEvidence, model, as_of: str | None, *,
            verify_quotes: bool = False, partial_answers: bool = False, second=None) -> SystemAnswer:
    out = compose_answer(question, evidence, model=model, as_of=as_of, verify_quotes=verify_quotes,
                         partial_answers=partial_answers, second=second)
    return SystemAnswer(answer=out.answer, cited_doc_ids=[c.doc_id for c in out.citations], abstained=out.abstained,
                        evidence_doc_ids=_evidence_ids(evidence),
                        extra={"second_opinion": out.second_opinion} if out.second_opinion else {})


class NaiveSystem:
    name = "naive"

    def __init__(self, client, embedder, model) -> None:
        self.client, self.embedder, self.model = client, embedder, model

    def answer(self, item: GoldenItem) -> SystemAnswer:
        hits = dense_search(self.client, self.embedder, item.question, tenant=item.tenant, k=KEEP)
        return _answer(item.question, ResolvedEvidence(chunks=hits), self.model, None)


class HybridSystem:
    name = "hybrid"

    def __init__(self, client, embedder, model, *, reranker, candidates: int = 30) -> None:
        self.retriever = HybridRetriever(client, embedder, reranker, candidates=candidates)
        self.model = model

    def answer(self, item: GoldenItem) -> SystemAnswer:
        hits = self.retriever.search(item.question, tenant=item.tenant, as_of=None, k=KEEP, include_superseded=True)
        return _answer(item.question, ResolvedEvidence(chunks=hits), self.model, None)


class FullSystem:
    name = "full"

    def __init__(self, client, embedder, model, resources: dict, *, reranker, candidates: int = 30,
                 verify_quotes: bool = False, partial_answers: bool = False, second=None) -> None:
        self.verify_quotes, self.partial_answers, self.second = verify_quotes, partial_answers, second
        """resources: tenant -> {"graph": VersionGraph, "changes": ChangeIndex}."""
        self.retriever = HybridRetriever(client, embedder, reranker, candidates=candidates)
        self.model = model
        self.resources = resources

    def answer(self, item: GoldenItem) -> SystemAnswer:
        graph: VersionGraph = self.resources[item.tenant]["graph"]
        as_of = resolve_as_of(item.as_of, graph.calendar, earliest=None)
        timeline = wants_history(item.question)  # from the wording, as a real request would be
        hits = self.retriever.search(item.question, tenant=item.tenant, as_of=as_of, k=KEEP,
                                     include_superseded=timeline)
        evidence = resolve_versions(hits, graph, self.resources[item.tenant]["changes"], self.retriever,
                                    tenant=item.tenant, as_of=as_of, query=item.question, keep=KEEP,
                                    timeline=timeline)
        return _answer(item.question, evidence, self.model, as_of.isoformat() if as_of else None,
                       verify_quotes=self.verify_quotes, partial_answers=self.partial_answers, second=self.second)


class AgenticSystem:
    """The A1 knowledge sub-graph: analyze -> retrieve -> resolve -> grade -> (rewrite -> retrieve)* -> answer,
    i.e. full plus a corrective loop. One model for every step, the same one the other systems answer with,
    so the comparison isolates the loop."""

    name = "agentic"

    def __init__(self, client, embedder, model, resources: dict, *, reranker, candidates: int = 30, settings=None,
                 second=None) -> None:
        from opspilot.agents.subgraphs.knowledge import KnowledgeDeps, build_knowledge_graph
        from opspilot.common.config import Settings

        retriever = HybridRetriever(client, embedder, reranker, candidates=candidates)
        settings = settings or Settings()
        settings.retrieval.keep = KEEP
        deps = KnowledgeDeps(retriever=retriever, graph_for=lambda t: resources[t]["graph"],
                             changes_for=lambda t: resources[t]["changes"],
                             calendar_for=lambda t: resources[t]["graph"].calendar,
                             small=model, strong=model, settings=settings, second=second)
        self.graph = build_knowledge_graph(deps)

    def answer(self, item: GoldenItem) -> SystemAnswer:
        out = self.graph.invoke({"question": item.question, "tenant": item.tenant, "as_of_raw": item.as_of})
        a = out["answer"]
        return SystemAnswer(answer=a.answer, cited_doc_ids=[c.doc_id for c in a.citations], abstained=a.abstained,
                            evidence_doc_ids=_evidence_ids(out.get("evidence")),
                            extra={"rewrites": out.get("rewrites", 0)})


class GraphOracle:
    def __init__(self, graphs: dict[str, VersionGraph]) -> None:
        self.graphs = graphs
        self._ids = {t: set(g.doc_ids()) for t, g in graphs.items()}

    def is_valid(self, tenant: str, doc_id: str, as_of: date) -> bool:
        return doc_id not in self._ids[tenant] or self.graphs[tenant].is_valid(doc_id, as_of)

    def as_of(self, tenant: str, raw: str | None) -> date:
        return resolve_as_of(raw, self.graphs[tenant].calendar, earliest=None) or date.today()

    def replacements(self, tenant: str, doc_id: str, as_of: date) -> list[str]:
        return self.graphs[tenant].replacements(doc_id, as_of) if doc_id in self._ids[tenant] else []
