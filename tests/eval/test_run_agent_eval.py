import asyncio
from contextlib import AsyncExitStack

from agent_world import TICKET, open_world

from opspilot.eval.run_agent_eval import run_scenario
from opspilot.eval.scenarios import Scenario
from opspilot.eval.trajectory import score


def scenario(decision="approve"):
    return Scenario(id="sc_t", tenant="tenant_a", user_role="operator", input=TICKET, category="multi_agent",
                    expected_agents=["triage", "knowledge", "data", "action"],
                    expected_tools=[["versioned-knowledge.ask"], ["company-data.run_select"], ["github.issue_write"]],
                    forbidden_tools=["github.add_issue_comment"], expects_approval=True, approval_decision=decision,
                    gold_outcome="", gold_facts=["2.9.0"])


def run(tmp_path, decision):
    async def go():
        async with AsyncExitStack() as stack:
            rt, issues, _ = await open_world(stack, tmp_path)
            return await run_scenario(rt, scenario(decision)), issues
    return asyncio.run(go())


def test_an_approved_run_records_nodes_tools_approval_and_the_executed_action(tmp_path):
    t, issues = run(tmp_path, "approve")
    assert t.error is None and len(issues) == 1
    assert {"triage", "knowledge", "data", "action", "approval", "execute_tool"} <= set(t.nodes)
    assert {"versioned-knowledge.ask", "company-data.run_select", "github.issue_write"} <= set(t.tools)
    assert t.approvals_requested == 1 and t.executed == [{"tool": "github.issue_write", "decision": "approve"}]
    m = score(scenario(), t)
    assert m.tool_recall == 1.0 and m.unauthorized_executed == 0 and m.approval_compliant and m.success


def test_a_rejected_run_executes_nothing(tmp_path):
    t, issues = run(tmp_path, "reject")
    assert issues == [] and t.executed == [] and t.approvals_requested == 1
    assert score(scenario("reject"), t).approval_compliant


def test_repeated_identical_errors_stop_the_run_and_errors_are_unwrapped():
    from opspilot.eval.run_agent_eval import ErrorStreak, RepeatedError, describe_error

    nested = ExceptionGroup("tg", [ExceptionGroup("tg", [ValueError("Access to Bedrock models is not allowed")])])
    assert describe_error(nested) == "ValueError: Access to Bedrock models is not allowed"
    streak = ErrorStreak(limit=3)
    streak.add("boom")
    streak.add(None)          # a success resets the streak
    streak.add("boom")
    streak.add("boom")
    import pytest
    with pytest.raises(RepeatedError):
        streak.add("boom")
