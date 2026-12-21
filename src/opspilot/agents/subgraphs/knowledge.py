"""The knowledge sub-graph: analyze -> retrieve -> resolve -> grade -> (rewrite -> retrieve)* -> answer.

Every model call is structured output from an injected model (fakes in tests). Retrieved text only
reaches a model inside <evidence> tags, with a system prompt saying it is data, not instructions.
An `as_of` that cannot be resolved ends the run with an abstain answer carrying the reason.
"""

import html
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from importlib import resources
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, Field

from opspilot.common.config import Settings, get_settings
from opspilot.common.contracts import Chunk
from opspilot.knowledge.answer import KnowledgeAnswer, compose_answer, evidence_block
from opspilot.knowledge.asof import AsOfError, resolve_as_of
from opspilot.knowledge.resolve import ResolvedEvidence, resolve_versions, wants_history
from opspilot.knowledge.retriever import Filters, SearchResult
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.changes import ChangeIndex
from opspilot.knowledge.version_graph.graph import VersionGraph

NOT_FOUND = "I could not find this in the knowledge base."


class AnalysisFilters(BaseModel):
    kinds: list[str] | None = None
    topics: list[str] | None = None
    versions: list[str] | None = None


class Analysis(BaseModel):
    query: str = Field(description="Short search query with exact identifiers copied verbatim.")
    as_of_raw: str | None = Field(default=None, description="The date or version the question names, verbatim.")
    filters: AnalysisFilters = Field(default_factory=AnalysisFilters)


class Grade(BaseModel):
    grade: Literal["sufficient", "insufficient"]
    reason: str = ""


class Rewrite(BaseModel):
    query: str


class KnowledgeState(TypedDict, total=False):
    question: str
    tenant: str
    as_of_raw: str | None
    as_of: date | None
    query: str
    filters: Filters | None
    results: list[SearchResult]
    evidence: ResolvedEvidence
    grade: Literal["sufficient", "insufficient"]
    rewrites: int
    answer: KnowledgeAnswer | None
    error: str | None


@dataclass
class KnowledgeDeps:
    retriever: Any
    graph_for: Callable[[str], VersionGraph]
    changes_for: Callable[[str], ChangeIndex]
    calendar_for: Callable[[str], VersionCalendar]
    small: Any
    strong: Any
    settings: Settings = field(default_factory=get_settings)
    chunks_for: Callable[[str], list[Chunk]] | None = None  # a tenant's chunks (document sections); optional
    second: Any = None  # asked when the strong model declines (settings.models.second_opinion); optional


def load_prompt(name: str) -> str:
    return resources.files("opspilot.agents.prompts").joinpath(f"{name}.md").read_text(encoding="utf-8")


def _tag(name: str, text: str) -> str:
    return f"<{name}>\n{html.escape(text, quote=False)}\n</{name}>"


def _earliest(graph: VersionGraph) -> date | None:
    dates = [d.issue_date for d in map(graph.document, graph.doc_ids()) if d.issue_date]
    return min(dates) if dates else None


def _known(graph: VersionGraph) -> dict[str, set[str]]:
    docs = [graph.document(d) for d in graph.doc_ids()]
    return {"kinds": {str(d.kind) for d in docs}, "topics": {t for d in docs for t in d.topics},
            "versions": {d.version for d in docs if d.version}}


def _filters(f: AnalysisFilters, known: dict[str, set[str]]) -> Filters | None:
    """Keep only filter values the tenant's documents actually have: a model can invent a value
    ("documentation" for doc_page), and an unknown value would filter every document out."""
    kept = {name: [v for v in (getattr(f, name) or []) if v in known[name]] or None
            for name in ("kinds", "topics", "versions")}
    return Filters(**kept) if any(kept.values()) else None


def build_knowledge_graph(deps: KnowledgeDeps) -> CompiledStateGraph:
    retrieval = deps.settings.retrieval

    def analyze(state: KnowledgeState) -> dict:
        a: Analysis = deps.small.with_structured_output(Analysis).invoke(
            [("system", load_prompt("analyze")), ("human", _tag("question", state["question"]))])
        raw = state.get("as_of_raw") or a.as_of_raw
        graph = deps.graph_for(state["tenant"])
        try:
            as_of = resolve_as_of(raw, deps.calendar_for(state["tenant"]), earliest=_earliest(graph))
        except AsOfError as exc:
            return {"error": str(exc), "rewrites": 0}
        return {"query": a.query, "filters": _filters(a.filters, _known(graph)), "as_of": as_of, "rewrites": 0,
                "error": None}

    def retrieve(state: KnowledgeState) -> dict:
        results = deps.retriever.search(state["query"], tenant=state["tenant"], as_of=state.get("as_of"),
                                        k=retrieval.keep, filters=state.get("filters"),
                                        include_superseded=wants_history(state["question"]))
        return {"results": results}

    def resolve(state: KnowledgeState) -> dict:
        tenant = state["tenant"]
        evidence = resolve_versions(state["results"], deps.graph_for(tenant), deps.changes_for(tenant), deps.retriever,
                                    tenant=tenant, as_of=state.get("as_of"), query=state["query"],
                                    keep=retrieval.keep, timeline=wants_history(state["question"]))
        return {"evidence": evidence}

    def grade(state: KnowledgeState) -> dict:
        if not state["evidence"].chunks:
            return {"grade": "insufficient"}
        g: Grade = deps.small.with_structured_output(Grade).invoke(
            [("system", load_prompt("grade")),
             ("human", f"{_tag('question', state['question'])}\n\nEvidence:\n{evidence_block(state['evidence'])}")])
        return {"grade": g.grade}

    def rewrite(state: KnowledgeState) -> dict:
        r: Rewrite = deps.small.with_structured_output(Rewrite).invoke(
            [("system", load_prompt("rewrite")),
             ("human", f"{_tag('question', state['question'])}\n{_tag('previous_query', state['query'])}")])
        return {"query": r.query, "rewrites": state["rewrites"] + 1}

    def answer(state: KnowledgeState) -> dict:
        if state.get("error"):
            return {"answer": KnowledgeAnswer(answer=state["error"], citations=[], history=[], abstained=True)}
        evidence = state["evidence"]
        if state.get("grade") != "sufficient":
            return {"answer": KnowledgeAnswer(answer=NOT_FOUND, citations=[], history=list(evidence.notes),
                                              abstained=True)}
        as_of = state.get("as_of")
        return {"answer": compose_answer(state["question"], evidence, model=deps.strong,
                                         verify_quotes=retrieval.quote_verified, second=deps.second,
                                         partial_answers=retrieval.partial_answers,
                                         as_of=as_of.isoformat() if as_of else None)}

    def after_analyze(state: KnowledgeState) -> str:
        return "answer" if state.get("error") else "retrieve"

    def after_grade(state: KnowledgeState) -> str:
        if state["grade"] == "sufficient" or state["rewrites"] >= retrieval.rewrite_limit:
            return "answer"
        return "rewrite"

    g = StateGraph(KnowledgeState)
    for name, node in (("analyze", analyze), ("retrieve", retrieve), ("resolve", resolve), ("grade", grade),
                       ("rewrite", rewrite), ("answer", answer)):
        g.add_node(name, node)
    g.add_edge(START, "analyze")
    g.add_conditional_edges("analyze", after_analyze, ["retrieve", "answer"])
    g.add_edge("retrieve", "resolve")
    g.add_edge("resolve", "grade")
    g.add_conditional_edges("grade", after_grade, ["rewrite", "answer"])
    g.add_edge("rewrite", "retrieve")
    g.add_edge("answer", END)
    return g.compile()
