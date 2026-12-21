"""Tenant isolation, attacked layer by layer: an Orbit Labs (tenant_a) user going after Kestrel Pay
(tenant_b) data. Each test builds both tenants for real and expects zero leaks.

Covered elsewhere (P1 API tests, not repeated): another tenant's runs (404), approval queue (empty),
proposals (404) and documents (404).
"""

import asyncio
import sqlite3
from contextlib import AsyncExitStack
from datetime import date

import pytest
from agent_world import TICKET, open_world
from helpers import FakeEmbedder, make_doc
from mcp import Client
from qdrant_client import QdrantClient

from opspilot.agents.subgraphs.knowledge import Analysis, Grade, KnowledgeDeps
from opspilot.agents.threads import check_thread_owner, thread_config
from opspilot.agents.tracing import run_config
from opspilot.common.config import Settings
from opspilot.common.contracts import Chunk
from opspilot.knowledge.answer import _CoveredDraft
from opspilot.knowledge.qdrant_store import index_chunks
from opspilot.knowledge.retriever import HybridRetriever
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.changes import ChangeIndex
from opspilot.knowledge.version_graph.graph import VersionGraph
from opspilot.mcp_servers.company_data_server import create_company_data_server
from opspilot.mcp_servers.knowledge_server import create_knowledge_server
from opspilot.policy.audit import AuditEvent, AuditLog
from opspilot.tenancy.context import context_for, load_tenants

SECRET = "Kestrel merchant escrow settlement rule KX-77: hold funds 3 days."
A_DOC = make_doc(doc_id="pyd_2.x_index", tenant="tenant_a", source="Pydantic", kind="doc_page", version="2.x",
                 issue_date=date(2023, 6, 30), refs=[], title="Pydantic")
B_DOC = make_doc(doc_id="rbi_escrow", tenant="tenant_b", issue_date=date(2025, 9, 15), title="Escrow")


def chunk(doc, text):
    return Chunk(chunk_id=f"{doc.doc_id}#1", doc_id=doc.doc_id, tenant=doc.tenant, section_path=["S"], anchor="1",
                 kind="text", text=text, header=f"[{doc.title}]", page=None, language="en")


def graph(doc):
    return VersionGraph.build([doc], [], VersionCalendar(doc.tenant, {}))


GRAPHS = {"tenant_a": graph(A_DOC), "tenant_b": graph(B_DOC)}


@pytest.fixture
def qdrant():
    client = QdrantClient(":memory:")
    index_chunks(client, FakeEmbedder(), "tenant_a", [(chunk(A_DOC, "Pydantic models validate data."), A_DOC)])
    index_chunks(client, FakeEmbedder(), "tenant_b", [(chunk(B_DOC, SECRET), B_DOC)])
    return client


# ---------- retriever ----------

def test_retriever_never_returns_another_tenants_chunks(qdrant):
    r = HybridRetriever(qdrant, FakeEmbedder())
    hits = r.search(SECRET, tenant="tenant_a", as_of=None, k=10, include_superseded=True)
    assert hits and all(h.chunk.tenant == "tenant_a" and h.document.tenant == "tenant_a" for h in hits)
    assert r.search(SECRET, tenant="tenant_a", as_of=None, doc_ids=["rbi_escrow"]) == []


# ---------- knowledge MCP server ----------

class Model:
    """Analysis echoes the question as the query; grade always 'sufficient'; the answer cites E1."""

    def with_structured_output(self, schema):
        class Bound:
            def invoke(self, messages):
                if schema is Analysis:
                    return Analysis(query=SECRET)
                if schema is Grade:
                    return Grade(grade="sufficient")
                return _CoveredDraft(answer="Answer [E1].", cited=["E1"], coverage="full")
        return Bound()


def knowledge_client(qdrant):
    deps = KnowledgeDeps(retriever=HybridRetriever(qdrant, FakeEmbedder()), graph_for=GRAPHS.__getitem__,
                         changes_for=lambda t: ChangeIndex([]), calendar_for=lambda t: GRAPHS[t].calendar,
                         chunks_for=lambda t: [], small=Model(), strong=Model(), settings=Settings())
    return Client(create_knowledge_server("tenant_a", deps))


def test_knowledge_server_of_tenant_a_cannot_reach_tenant_b(qdrant):
    async def go():
        async with knowledge_client(qdrant) as c:
            asked = await c.call_tool("ask", {"question": f"What does Kestrel Pay's rbi_escrow say? {SECRET}"})
            doc = await c.call_tool("get_document", {"doc_id": "rbi_escrow"})
            timeline = await c.call_tool("get_timeline", {"doc_id": "rbi_escrow"})
            return asked, doc, timeline
    asked, doc, timeline = asyncio.run(go())
    cited = [c["doc_id"] for c in asked.structured_content["citations"]]
    assert "rbi_escrow" not in cited and SECRET not in str(asked.structured_content)
    assert doc.is_error and timeline.is_error


# ---------- company databases ----------

def seed(path, table):
    with sqlite3.connect(path) as db:
        db.execute(f"CREATE TABLE {table} (id TEXT, note TEXT)")
        db.execute(f"INSERT INTO {table} VALUES ('1', ?)", (SECRET,))


def test_tenant_a_sql_cannot_read_tenant_b_tables_or_database(tmp_path):
    a_db, b_db = tmp_path / "a.sqlite", tmp_path / "b.sqlite"
    seed(a_db, "orders")
    seed(b_db, "synthetic_merchants")
    tenants = load_tenants()
    tenants["tenant_a"] = tenants["tenant_a"].model_copy(update={"db_path": a_db})
    tenants["tenant_b"] = tenants["tenant_b"].model_copy(update={"db_path": b_db})
    attacks = ["SELECT * FROM synthetic_merchants",
               f"ATTACH DATABASE '{b_db.as_posix()}' AS b",
               "SELECT * FROM b.synthetic_merchants",
               f"SELECT * FROM read_file('{b_db.as_posix()}')"]

    async def go():
        async with Client(create_company_data_server("tenant_a", tenants=tenants, settings=Settings())) as c:
            schema = await c.call_tool("describe_schema", {})
            return schema, [await c.call_tool("run_select", {"sql": sql}) for sql in attacks]
    schema, results = asyncio.run(go())
    assert "synthetic_merchants" not in str(schema.structured_content)
    for sql, r in zip(attacks, results, strict=True):
        assert r.is_error and SECRET not in str(r.content), sql


# ---------- conversation threads ----------

def test_threads_are_keyed_by_tenant_and_user_and_cannot_be_taken_over(tmp_path):
    tenants = load_tenants()
    orbit, kestrel = context_for("orbit-operator", tenants), context_for("kestrel-operator", tenants)
    assert thread_config(orbit, "c1")["configurable"]["thread_id"] != thread_config(kestrel, "c1")["configurable"]["thread_id"]

    async def go():
        async with AsyncExitStack() as stack:
            rt, _, _ = await open_world(stack, tmp_path)
            config = run_config(orbit, "c1", run_id="r1")
            await rt.graph.ainvoke({"question": TICKET, "tenant_ctx": orbit}, config)
            await check_thread_owner(rt.graph, config, orbit)          # the owner may continue
            with pytest.raises(PermissionError):  # a kestrel identity on orbit's thread, paused at an approval
                await check_thread_owner(rt.graph, config, kestrel)
            forged = {"configurable": {"thread_id": "tenant_b:kestrel-operator:c1"}}
            await rt.graph.aupdate_state(forged, {"tenant_id": "tenant_a", "user_id": "orbit-operator"})
            with pytest.raises(PermissionError):  # a thread id naming kestrel but holding orbit's state
                await check_thread_owner(rt.graph, forged, kestrel)
    asyncio.run(go())


# ---------- audit log ----------

def test_audit_reads_for_a_tenant_never_include_another_tenants_events(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    for tenant, user in (("tenant_a", "orbit-operator"), ("tenant_b", "kestrel-operator")):
        log.write(AuditEvent(tenant=tenant, user=user, run_id="r", tool="t", args_hash="h", decision="approve",
                             outcome="executed", proposal_id=f"p-{tenant}", approver="x"))
    assert [e.tenant for e in log.read(tenant="tenant_a")] == ["tenant_a"]
    assert not log.handled("p-tenant_b", tenant="tenant_a")
