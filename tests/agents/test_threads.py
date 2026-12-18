import asyncio

import pytest

from opspilot.agents.graph import AgentDeps, build_graph
from opspilot.agents.state import NextStep, Triage
from opspilot.agents.threads import open_checkpointer, thread_config
from opspilot.common.config import Settings
from opspilot.tenancy.context import TenantConfig, TenantContext


def ctx(tenant, user="u1"):
    cfg = TenantConfig(name=tenant, display_name=tenant, adapters=[], db_path="x.sqlite", collection=f"kb_{tenant}",
                       demo_users=[], allowed_tools=[])
    return TenantContext(tenant_id=tenant, user_id=user, role="operator", config=cfg)


class Small:
    def with_structured_output(self, schema):
        reply = {"Triage": Triage(intent="knowledge", severity="sev4", owner_team="t", plan=["x"]),
                 "NextStep": NextStep(next="knowledge", reason="r")}[schema.__name__]

        class Bound:
            def invoke(self, messages):
                return reply
        return Bound()


def deps(seen):
    async def knowledge(state):
        seen.append(dict(state.get("findings", {})))
        return {"findings": {**state.get("findings", {}), f"turn{len(seen)}": "found"}, "next_agent": "finish"}

    def finish(state):
        return {"answer": "ok"}

    s = Settings()
    s.agents.max_steps = 1
    return AgentDeps(small=Small(), knowledge=knowledge, data=finish, action=finish, synthesize=finish,
                     abstain=finish, settings=s)


def test_thread_ids_come_from_tenant_user_and_conversation():
    assert thread_config(ctx("tenant_a"), "c1") == {"configurable": {"thread_id": "tenant_a:u1:c1"}}
    assert thread_config(ctx("tenant_b"), "c1") != thread_config(ctx("tenant_a"), "c1")


def test_second_turn_sees_first_turns_findings_and_other_tenants_cannot_load_it(tmp_path):
    async def go():
        seen = []
        async with open_checkpointer(tmp_path / "checkpoints.sqlite") as saver:
            graph = build_graph(deps(seen), checkpointer=saver)
            a = ctx("tenant_a")
            await graph.ainvoke({"question": "q1", "tenant_ctx": a}, thread_config(a, "c1"))
            await graph.ainvoke({"question": "q2", "tenant_ctx": a}, thread_config(a, "c1"))
            assert "turn1" in seen[1]
            b = ctx("tenant_b")
            assert (await graph.aget_state(thread_config(b, "c1"))).values == {}
            with pytest.raises(PermissionError):
                await graph.ainvoke({"question": "q3", "tenant_ctx": b}, {"configurable": {"thread_id": "tenant_a:u1:c1"}})
    asyncio.run(go())
