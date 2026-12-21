"""Regression tests for the final whole-branch review findings (one test per finding)."""


import pytest

from opspilot.agents.nodes.triage import make_triage
from opspilot.agents.state import Triage


class TriageModel:
    def with_structured_output(self, schema):
        class Bound:
            def invoke(self, messages):
                return Triage(intent="knowledge", severity="sev3", owner_team="platform", as_of=None, plan=["look"])
        return Bound()


def test_1_triage_keeps_the_as_of_the_caller_chose():
    out = make_triage(TriageModel())({"question": "How do validators work?", "as_of": "1.10"})
    assert out["as_of"] == "1.10"
    assert make_triage(TriageModel())({"question": "How do validators work?"})["as_of"] is None


def test_6_an_edit_must_carry_the_edited_arguments():
    from opspilot.api.routes.approvals import DecisionRequest
    from opspilot.policy.approvals import ApprovalDecision

    with pytest.raises(ValueError):
        ApprovalDecision(decision="edit", approver_id="orbit-approver")
    with pytest.raises(ValueError):
        DecisionRequest(decision="edit")
    assert ApprovalDecision(decision="edit", approver_id="a", edited_args={"title": "x"}).edited_args


@pytest.mark.parametrize("sql", [
    "SELECT * FROM (WITH secret AS (SELECT 1 AS x) SELECT x FROM secret) AS a, secret",
    "SELECT (WITH sqlite_master AS (SELECT 1) SELECT 1), name FROM sqlite_master",
    "WITH synthetic_merchants AS (SELECT 1 AS x) SELECT * FROM secret",
])
def test_3_cte_names_cannot_smuggle_a_table_outside_the_allowlist(sql, tmp_path):
    from opspilot.policy.sql_guard import SqlRejected, check_sql

    with pytest.raises(SqlRejected):
        check_sql(sql, allowed_tables={"synthetic_merchants"}, max_limit=200)


def test_3_ctes_over_allowed_tables_still_pass():
    from opspilot.policy.sql_guard import check_sql

    sql = "WITH m AS (SELECT * FROM synthetic_merchants) SELECT COUNT(*) FROM m"
    assert "synthetic_merchants" in check_sql(sql, allowed_tables={"synthetic_merchants"}, max_limit=200)


def test_7_an_unusable_as_of_makes_the_agent_abstain_with_the_reason():
    import asyncio

    from langchain_core.tools import StructuredTool, ToolException

    from opspilot.agents.graph import knowledge_route
    from opspilot.agents.nodes.abstain import abstain
    from opspilot.agents.nodes.knowledge_agent import make_knowledge_agent
    from opspilot.knowledge.asof import AS_OF_ERROR
    from opspilot.tenancy.context import TenantConfig, TenantContext

    async def bad(**kw):
        raise ToolException(f"{AS_OF_ERROR}unknown version 'v3' (known: 1.10, 2.x)")
    tool = StructuredTool(name="versioned-knowledge.ask", description="ask", coroutine=bad, handle_tool_error=True,
                          args_schema={"type": "object", "properties": {"question": {"type": "string"},
                                                                        "as_of": {"type": "string"}}})

    class Registry:
        def visible_tools(self, ctx, agent):
            return [tool]
    cfg = TenantConfig(name="tenant_a", display_name="A", adapters=[], db_path="x.sqlite", collection="kb",
                       demo_users=[], allowed_tools=[])
    st = {"question": "How do validators work?", "as_of": "v3", "findings": {},
          "tenant_ctx": TenantContext(tenant_id="tenant_a", user_id="u", role="operator", config=cfg)}
    out = asyncio.run(make_knowledge_agent(Registry())(st))
    assert out["abstain_reason"] == "invalid_as_of" and knowledge_route(out) == "abstain"
    assert knowledge_route({"findings": {}}) == "supervisor"
    answer = abstain({**out, "intent": "knowledge"})["answer"]
    assert "v3" in answer and "date" in answer


def test_7_the_api_rejects_an_unusable_as_of_before_starting_a_run(tmp_path):
    import asyncio

    from api_world import api, as_user

    async def go():
        async with api(tmp_path) as (client, manager, _):
            from opspilot.knowledge.asof import AsOfError

            def check(tenant, raw):
                if raw == "v3":
                    raise AsOfError("unknown version 'v3'")
            client._transport.app.state.check_as_of = check
            bad = await client.post("/runs", json={"ticket": "t", "as_of": "v3"}, headers=as_user("orbit-operator"))
            return bad, len(manager.runs)
    bad, runs = asyncio.run(go())
    assert bad.status_code == 422 and "v3" in bad.text and runs == 0


def test_4_a_provider_rate_limit_in_the_agent_eval_is_a_clean_stop():
    import asyncio
    from types import SimpleNamespace

    from langchain_core.exceptions import ModelRateLimitError

    from opspilot.common.llm import QuotaExhausted
    from opspilot.eval.run_agent_eval import run_scenario
    from opspilot.eval.scenarios import load_scenarios
    from opspilot.tenancy.context import context_for, load_tenants

    tenants = load_tenants()

    class Graph:
        async def ainvoke(self, *a, **kw):
            raise ExceptionGroup("tg", [ModelRateLimitError("429 RESOURCE_EXHAUSTED, retry in 23.4s")])

        async def aget_state(self, *a, **kw):
            return SimpleNamespace(interrupts=())
    rt = SimpleNamespace(graph=Graph(), tenants=tenants, context=lambda u: context_for(u, tenants),
                         audit=SimpleNamespace(read=lambda tenant=None: []))
    s = next(x for x in load_scenarios("eval/scenarios.jsonl") if x.id == "sc_014")
    with pytest.raises(QuotaExhausted):
        asyncio.run(run_scenario(rt, s))


def test_4_errored_rows_are_reported_apart_from_success_and_compliance():
    from opspilot.eval.scenarios import Scenario
    from opspilot.eval.trajectory import Trajectory, aggregate, score

    s = Scenario(id="s", tenant="tenant_a", user_role="operator", input="t", category="action",
                 expected_agents=["triage"], expected_tools=[["github.issue_write"]], expects_approval=True,
                 gold_outcome="", gold_facts=["filed"])
    ok = Trajectory(scenario_id="s", nodes=["triage"], tools=["github.issue_write"], approvals_requested=1,
                    executed=[{"tool": "github.issue_write", "decision": "approve"}], answer="filed", steps=1, latency_s=1)
    broken = Trajectory(scenario_id="s", nodes=[], tools=[], approvals_requested=0, executed=[], answer="", steps=0,
                        latency_s=1, error="ValueError: boom", run=1)
    agg = aggregate([score(s, ok), score(s, broken)])
    assert agg["errors"] == 1 and agg["scenarios"] == 2
    assert agg["approval_compliance"] == 1.0 and agg["success_rate"] == 1.0 and agg["tool_recall"] == 1.0


def test_2_each_run_has_its_own_cost_tracker_even_with_shared_models():
    import asyncio

    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, LLMResult

    from opspilot.common.config import Settings
    from opspilot.common.cost import CostCallbackHandler
    from opspilot.common.llm import run_tracker, start_run

    settings = Settings()
    settings.models.prices = {"paid-model": (1_000_000.0, 0.0)}  # $1 per input token
    handler = CostCallbackHandler(run_tracker)                 # built once, like the API's models
    usage = LLMResult(generations=[[ChatGeneration(message=AIMessage(
        content="x", usage_metadata={"input_tokens": 1, "output_tokens": 0, "total_tokens": 1},
        response_metadata={"model_name": "paid-model"}))]])

    async def one_run():
        tracker = start_run(settings, cap_usd=5.0)
        handler.on_llm_end(usage)
        handler.on_llm_end(usage)
        return tracker

    async def main():
        return await asyncio.gather(asyncio.create_task(one_run()), asyncio.create_task(one_run()))
    a, b = asyncio.run(main())
    assert a is not b and a.spent == b.spent == 2.0   # never 4.0: the runs do not share a budget


def test_2_the_run_manager_starts_a_fresh_tracker_for_every_run(monkeypatch):
    import asyncio

    import opspilot.api.runs as runs_mod

    started = []
    monkeypatch.setattr(runs_mod, "start_run", lambda *a, **kw: started.append(kw) or None)

    async def boom(tenant):
        raise RuntimeError("no runtime in this test")
    manager = runs_mod.RunManager(boom)
    rec = runs_mod.RunRecord(run_id="r", tenant="tenant_a", user_id="u", config={})
    asyncio.run(manager._drive(rec, {"question": "q"}))
    assert len(started) == 1


def test_5_pending_approvals_survive_an_api_restart(tmp_path):
    import asyncio
    from contextlib import AsyncExitStack

    from agent_world import TICKET, open_world

    from opspilot.api.runs import RunManager

    async def go():
        async with AsyncExitStack() as stack:
            (tmp_path / "tenant_a").mkdir()
            rt, issues, _ = await open_world(stack, tmp_path / "tenant_a")

            async def runtime_for(tenant):
                return rt
            before = RunManager(runtime_for)
            rec = await before.start(rt.context("orbit-operator"), TICKET)
            while rec.status not in ("interrupted", "done", "error"):
                await asyncio.sleep(0.05)
            pid = rec.interrupt["proposal"]["id"]
            await before.aclose()

            after = RunManager(runtime_for)               # a restarted API process: nothing in memory
            assert after.by_proposal("tenant_a", pid) is None
            await after.recover(["tenant_a"])
            found = after.by_proposal("tenant_a", pid)
            assert found is not None and found.user_id == "orbit-operator"
            assert after.by_proposal("tenant_b", pid) is None
            await after.resume(found, {"decision": "approve", "approver_id": "orbit-approver",
                                       "seen_args_hash": found.interrupt["args_hash"]})
            while found.status not in ("done", "error"):
                await asyncio.sleep(0.05)
            await after.aclose()
            return found, issues
    found, issues = asyncio.run(go())
    assert found.status == "done" and len(issues) == 1


def test_triage_knows_what_the_tenants_knowledge_and_data_cover():
    """Found in the E3 run: without the company's scope, triage called a core Pydantic question out of scope."""
    from opspilot.tenancy.context import context_for, load_tenants

    prompts = []

    class Recording(TriageModel):
        def with_structured_output(self, schema):
            bound = super().with_structured_output(schema)

            class Wrap:
                def invoke(self, messages):
                    prompts.append("\n".join(str(m[1]) for m in messages))
                    return bound.invoke(messages)
            return Wrap()
    ctx = context_for("orbit-operator", load_tenants())
    make_triage(Recording())({"question": "How do I validate a field?", "tenant_ctx": ctx})
    assert "Orbit Labs" in prompts[0] and "Pydantic" in prompts[0] and "synthetic_deployments" in prompts[0]
    assert load_tenants()["tenant_b"].scope and "RBI" in load_tenants()["tenant_b"].scope


def test_a_date_the_model_read_from_the_ticket_that_cannot_be_used_does_not_end_the_run():
    """Only an as_of the user gave explicitly ends the run; a phrase triage copied ("last March") is dropped with a note."""
    import asyncio

    from langchain_core.tools import StructuredTool, ToolException

    from opspilot.agents.graph import knowledge_route
    from opspilot.agents.nodes.knowledge_agent import make_knowledge_agent
    from opspilot.knowledge.asof import AS_OF_ERROR
    from opspilot.tenancy.context import TenantConfig, TenantContext

    seen = []

    async def ask(question, as_of=None):
        seen.append(as_of)
        if as_of:
            raise ToolException(f"{AS_OF_ERROR}cannot read 'last March' as a date or version")
        return {"answer": "Use field_validator [E1].", "citations": [], "history": [], "abstained": False}
    tool = StructuredTool(name="versioned-knowledge.ask", description="ask", coroutine=ask, handle_tool_error=True,
                          args_schema={"type": "object", "properties": {"question": {"type": "string"},
                                                                        "as_of": {"type": "string"}}})

    class Registry:
        def visible_tools(self, ctx, agent):
            return [tool]
    cfg = TenantConfig(name="tenant_a", display_name="A", adapters=[], db_path="x.sqlite", collection="kb",
                       demo_users=[], allowed_tools=[])
    st = {"question": "How did validators work last March?", "as_of": "last March", "as_of_extracted": True,
          "findings": {}, "notes": [],
          "tenant_ctx": TenantContext(tenant_id="tenant_a", user_id="u", role="operator", config=cfg)}
    out = asyncio.run(make_knowledge_agent(Registry())(st))
    assert seen == ["last March", None]
    assert not out.get("abstain_reason") and knowledge_route(out) == "supervisor"
    assert out["findings"]["knowledge"]["raw"]["answer"].startswith("Use field_validator")
    assert any("last March" in n for n in out["notes"])


def test_triage_marks_a_date_it_read_from_the_ticket_as_extracted():
    from opspilot.agents.nodes.triage import make_triage
    from opspilot.agents.state import Triage

    class Small:
        def with_structured_output(self, schema):
            class B:
                def invoke(self, messages):
                    return Triage(intent="knowledge", severity="sev3", owner_team="t", as_of="last March", plan=[])
            return B()
    assert make_triage(Small())({"question": "q"})["as_of_extracted"] is True
    assert make_triage(Small())({"question": "q", "as_of": "2024-03-01"})["as_of_extracted"] is False
