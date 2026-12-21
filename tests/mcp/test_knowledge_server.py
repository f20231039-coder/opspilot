import asyncio
from datetime import date

import pytest
from helpers import make_doc
from mcp import Client

from opspilot.agents.subgraphs.knowledge import Analysis, Grade, KnowledgeDeps
from opspilot.common.config import Settings
from opspilot.common.contracts import Chunk
from opspilot.knowledge.answer import _CoveredDraft
from opspilot.knowledge.retriever import SearchResult
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.changes import ApiChange, ChangeIndex
from opspilot.knowledge.version_graph.graph import VersionGraph
from opspilot.knowledge.version_graph.raw_edges import RawEdge
from opspilot.mcp_servers.knowledge_server import create_knowledge_server

CAL = VersionCalendar("tenant_a", {"1.10": date(2022, 8, 30), "2.0": date(2023, 6, 30)})
OLD = make_doc(doc_id="kb_old", tenant="tenant_a", source="Docs", kind="doc_page", version="1.10",
               issue_date=date(2022, 8, 30), refs=[], title="Validators (old)", topics=["x"])
NEW = make_doc(doc_id="kb_new", tenant="tenant_a", source="Docs", kind="doc_page", version="2.x",
               issue_date=date(2023, 6, 30), refs=[], title="Validators", topics=["x"])
GRAPH = VersionGraph.build([OLD, NEW], [RawEdge(
    tenant="tenant_a", source_doc="kb_new", type="supersedes", target_doc="kb_old", effective_date=None,
    effective_version="2.0", evidence_text="e", method="version_history", confidence=1.0)], CAL)
CHANGES = ChangeIndex([
    ApiChange(tenant="tenant_a", old_symbol="validator", new_symbol="field_validator", change="deprecated",
              version="2.0", evidence="x", source_doc="kb_new"),
    ApiChange(tenant="tenant_a", old_symbol="old_thing", new_symbol=None, change="removed",
              version="1.10", evidence="y", source_doc="kb_new"),
])
CHUNK = Chunk(chunk_id="kb_new#a", doc_id="kb_new", tenant="tenant_a", section_path=["Validators", "Field"],
              anchor="a", kind="text", text="Use @field_validator.", header="h", page=None, language="en")


class Retriever:
    def search(self, query, *, tenant, as_of, k=8, filters=None, doc_ids=None, include_superseded=False):
        return [SearchResult(CHUNK, GRAPH.document("kb_new"), 1.0)]


class Model:
    def __init__(self, **replies):
        self.replies = replies

    def with_structured_output(self, schema):
        reply = self.replies[schema.__name__]

        class Bound:
            def invoke(self, messages):
                return reply

        return Bound()


def server():
    deps = KnowledgeDeps(retriever=Retriever(), graph_for=lambda t: GRAPH, changes_for=lambda t: CHANGES,
                         calendar_for=lambda t: CAL, chunks_for=lambda t: [CHUNK],
                         small=Model(Analysis=Analysis(query="validators"), Grade=Grade(grade="sufficient")),
                         strong=Model(_CoveredDraft=_CoveredDraft(answer="Use it [E1].", cited=["E1"], coverage="full")),
                         settings=Settings())
    return create_knowledge_server("tenant_a", deps)


def call(name, args=None):
    async def go():
        async with Client(server()) as c:
            return await c.call_tool(name, args or {})
    return asyncio.run(go())


def test_tools_are_listed_and_none_takes_a_tenant():
    async def go():
        async with Client(server()) as c:
            return (await c.list_tools()).tools
    tools = {t.name: t for t in asyncio.run(go())}
    assert set(tools) == {"ask", "get_document", "get_timeline", "list_changes"}
    for t in tools.values():
        assert not {"tenant", "tenant_id"} & set(t.input_schema.get("properties", {})), t.name


def test_ask_returns_an_answer_with_citations():
    r = call("ask", {"question": "How do I validate a field?"})
    assert not r.is_error
    assert r.structured_content["abstained"] is False
    assert r.structured_content["citations"][0]["doc_id"] == "kb_new"


def test_bad_as_of_is_a_tool_error_with_the_reason():
    r = call("ask", {"question": "How do validators work?", "as_of": "v9"})
    assert r.is_error and "v9" in r.content[0].text


def test_get_document_returns_the_document_and_its_sections():
    r = call("get_document", {"doc_id": "kb_new"})
    assert not r.is_error
    assert r.structured_content["document"]["doc_id"] == "kb_new"
    assert r.structured_content["sections"][0]["path"] == ["Validators", "Field"]


def test_another_tenants_document_is_not_found():
    r = call("get_document", {"doc_id": "kb_of_tenant_b"})
    assert r.is_error and "not found" in r.content[0].text.lower()
    assert call("get_timeline", {"doc_id": "kb_of_tenant_b"}).is_error


def test_timeline_lists_the_documents_edges():
    r = call("get_timeline", {"doc_id": "kb_old"})
    edges = r.structured_content["result"]
    assert [(e["source_doc"], e["type"], e["target_doc"]) for e in edges] == [("kb_new", "supersedes", "kb_old")]


def test_list_changes_filters_by_version_and_symbol():
    since = call("list_changes", {"since_version": "2.0"}).structured_content["result"]
    assert [c["old_symbol"] for c in since] == ["validator"]
    sym = call("list_changes", {"symbol": "old_thing"}).structured_content["result"]
    assert [c["change"] for c in sym] == ["removed"]
    assert len(call("list_changes").structured_content["result"]) == 2


def test_ask_reports_what_its_model_calls_cost_so_the_calling_run_can_charge_it():
    from opspilot.common.llm import run_tracker

    class Priced(Model):
        def with_structured_output(self, schema):
            bound = super().with_structured_output(schema)

            class B:
                def invoke(self, messages):
                    run_tracker().add("m", input_tokens=1000, output_tokens=0)  # what a priced model reports
                    return bound.invoke(messages)
            return B()
    settings = Settings()
    settings.models.prices = {"m": (10.0, 0.0)}  # $0.01 per call
    deps = KnowledgeDeps(retriever=Retriever(), graph_for=lambda t: GRAPH, changes_for=lambda t: CHANGES,
                         calendar_for=lambda t: CAL, chunks_for=lambda t: [CHUNK],
                         small=Priced(Analysis=Analysis(query="validators"), Grade=Grade(grade="sufficient")),
                         strong=Priced(_CoveredDraft=_CoveredDraft(answer="Use it [E1].", cited=["E1"], coverage="full")),
                         settings=settings)

    async def go():
        async with Client(create_knowledge_server("tenant_a", deps=deps)) as c:
            return (await c.call_tool("ask", {"question": "How do I validate a field?"})).structured_content
    out = asyncio.run(go())
    assert out["cost_usd"] == pytest.approx(0.03)  # analyze + grade + compose
