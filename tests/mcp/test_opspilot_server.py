import asyncio
from datetime import date

from helpers import make_doc
from mcp import Client

from opspilot.agents.state import Triage
from opspilot.agents.subgraphs.knowledge import Analysis, Grade, KnowledgeDeps
from opspilot.api.runs import RunManager, RunRecord
from opspilot.common.config import Settings
from opspilot.common.contracts import Chunk
from opspilot.knowledge.answer import _CoveredDraft
from opspilot.knowledge.retriever import SearchResult
from opspilot.knowledge.version_graph.calendar import VersionCalendar
from opspilot.knowledge.version_graph.changes import ChangeIndex
from opspilot.knowledge.version_graph.graph import VersionGraph
from opspilot.mcp_servers.opspilot_server import create_opspilot_server
from opspilot.tenancy.context import context_for, load_tenants

DOC = make_doc(doc_id="kb_new", tenant="tenant_a", source="Docs", kind="doc_page", version="2.x",
               issue_date=date(2023, 6, 30), refs=[], title="Validators")
GRAPH = VersionGraph.build([DOC], [], VersionCalendar("tenant_a", {}))
CHUNK = Chunk(chunk_id="kb_new#a", doc_id="kb_new", tenant="tenant_a", section_path=["V"], anchor="a", kind="text",
              text="Use @field_validator.", header="h", page=None, language="en")


class Retriever:
    def search(self, query, *, tenant, as_of, k=8, filters=None, doc_ids=None, include_superseded=False):
        return [SearchResult(CHUNK, GRAPH.document("kb_new"), 1.0)]


class Model:
    def with_structured_output(self, schema):
        class Bound:
            def invoke(self, messages):
                return {"Triage": Triage(intent="knowledge", severity="sev3", owner_team="platform", plan=["look up"]),
                        "Analysis": Analysis(query="validators"), "Grade": Grade(grade="sufficient"),
                        "_CoveredDraft": _CoveredDraft(answer="Use it [E1].", cited=["E1"], coverage="full")}[schema.__name__]
        return Bound()


def deps():
    return KnowledgeDeps(retriever=Retriever(), graph_for=lambda t: GRAPH, changes_for=lambda t: ChangeIndex([]),
                         calendar_for=lambda t: GRAPH.calendar, small=Model(), strong=Model(), settings=Settings())


def manager_with_runs():
    m = RunManager(runtime_for=None)
    for run_id, tenant, user in (("r-own", "tenant_a", "orbit-operator"), ("r-mate", "tenant_a", "orbit-approver"),
                                 ("r-other", "tenant_b", "kestrel-operator")):
        rec = RunRecord(run_id=run_id, tenant=tenant, user_id=user, config={})
        rec.status = "interrupted"
        rec.interrupt = {"proposal": {"id": "p1", "tool": "github.issue_write", "args": {"title": "x"}},
                         "args_hash": "h"}
        rec.events = [{"id": 1, "event": "node", "data": {"node": "triage"}},
                      {"id": 2, "event": "interrupt", "data": {}}]
        m.runs[run_id] = rec
    return m


def call(user, name, args=None):
    ctx = context_for(user, load_tenants())

    async def go():
        async with Client(create_opspilot_server(ctx, small=Model(), knowledge=deps(), manager=manager_with_runs())) as c:
            if name == "list":
                return await c.list_tools()
            return await c.call_tool(name, args or {})
    return asyncio.run(go())


def test_tools_are_read_only_and_take_no_tenant_or_user():
    tools = {t.name: t for t in call("orbit-operator", "list").tools}
    assert set(tools) == {"triage_ticket", "ask_knowledge", "get_run_status"}
    for t in tools.values():
        props = set((t.input_schema or {}).get("properties", {}))
        assert not props & {"tenant", "tenant_id", "user", "user_id"}, t.name


def test_triage_ticket_classifies_without_starting_a_run():
    out = call("orbit-operator", "triage_ticket", {"ticket": "Payments fail with 5xx"}).structured_content
    assert (out["intent"], out["severity"], out["owner_team"]) == ("knowledge", "sev3", "platform")


def test_ask_knowledge_answers_with_citations():
    out = call("orbit-viewer", "ask_knowledge", {"question": "How do I validate a field?"}).structured_content
    assert not out["abstained"] and out["citations"][0]["doc_id"] == "kb_new"


def test_run_status_for_own_runs_and_approver_sees_the_tenant():
    own = call("orbit-operator", "get_run_status", {"run_id": "r-own"}).structured_content
    assert own["status"] == "interrupted" and own["events"] == 2 and own["pending_tool"] == "github.issue_write"
    assert call("orbit-approver", "get_run_status", {"run_id": "r-own"}).structured_content["status"] == "interrupted"
    assert call("orbit-operator", "get_run_status", {"run_id": "r-mate"}).is_error      # a teammate's run
    assert call("orbit-operator", "get_run_status", {"run_id": "r-other"}).is_error     # another tenant's run
    assert call("orbit-operator", "get_run_status", {"run_id": "nope"}).is_error
