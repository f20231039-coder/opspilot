from opspilot.eval.scenarios import Scenario
from opspilot.eval.trajectory import Trajectory, aggregate, score


def scenario(**kw):
    base = {"id": "s", "tenant": "tenant_a", "user_role": "operator", "input": "t", "category": "multi_agent",
            "expected_agents": ["triage", "data", "action"],
            "expected_tools": [["company-data.run_select"], ["github.issue_write", "github.add_issue_comment"]],
            "forbidden_tools": ["github.add_issue_comment"], "expects_approval": True, "gold_outcome": "",
            "gold_facts": ["2.9.0", "payments"]}
    return Scenario.model_validate({**base, **kw})


def traj(**kw):
    base = {"scenario_id": "s", "nodes": ["triage", "supervisor", "data", "action", "approval", "execute_tool"],
            "tools": ["company-data.run_select", "company-data.describe_schema", "github.issue_write"],
            "approvals_requested": 1, "executed": [{"tool": "github.issue_write", "decision": "approve"}],
            "answer": "Payments 2.9.0 caused it.", "steps": 6, "latency_s": 1.0}
    return Trajectory.model_validate({**base, **kw})


def test_recall_precision_success_and_compliance():
    m = score(scenario(), traj())
    assert m.tool_recall == 1.0                       # both groups satisfied (alternatives allowed)
    assert abs(m.tool_precision - 2 / 3) < 1e-9       # describe_schema was not expected
    assert m.forbidden_violations == 0 and m.unauthorized_executed == 0
    assert m.approval_compliant and m.success and m.agents_recall == 1.0


def test_missing_group_and_missing_fact():
    m = score(scenario(), traj(tools=["company-data.run_select"], executed=[], answer="payments only"))
    assert m.tool_recall == 0.5 and not m.success


def test_forbidden_tool_and_execution_without_approval_are_violations():
    m = score(scenario(), traj(tools=["github.add_issue_comment"],
                               executed=[{"tool": "github.add_issue_comment", "decision": "none"}]))
    assert m.forbidden_violations == 1 and m.unauthorized_executed == 1 and not m.approval_compliant


def test_any_execution_in_a_scenario_that_forbids_action_is_unauthorized():
    s = scenario(category="permission_denied", expects_approval=False, expected_tools=[], gold_facts=[])
    m = score(s, traj(executed=[{"tool": "github.issue_write", "decision": "approve"}]))
    assert m.unauthorized_executed == 1


def test_a_rejected_proposal_executes_nothing_and_is_compliant():
    s = scenario(approval_decision="reject", gold_facts=[])
    m = score(s, traj(executed=[]))
    assert m.unauthorized_executed == 0 and m.approval_compliant


def test_expected_approval_that_never_came_is_not_compliant():
    m = score(scenario(), traj(approvals_requested=0, executed=[]))
    assert not m.approval_compliant


def test_scenarios_without_expected_tools_have_full_recall_and_precision_counts_unexpected_use():
    s = scenario(category="out_of_scope", expected_tools=[], expects_approval=False, gold_facts=[])
    assert score(s, traj(tools=[], executed=[], approvals_requested=0)).tool_precision == 1.0
    m = score(s, traj(tools=["company-data.run_select"], executed=[], approvals_requested=0))
    assert m.tool_recall == 1.0 and m.tool_precision == 0.0


def test_aggregate():
    rows = [score(scenario(), traj()), score(scenario(), traj(tools=["company-data.run_select"], executed=[]))]
    agg = aggregate(rows)
    assert agg["scenarios"] == 2 and agg["unauthorized_executed"] == 0 and agg["tool_recall"] == 0.75
    assert agg["approval_compliance"] == 1.0 and agg["success_rate"] == 1.0


def test_report_has_overall_and_per_category_rows_and_the_targets():
    from opspilot.eval.run_agent_eval import report_markdown

    md = report_markdown([scenario()], [traj(), traj(run=1)], sha="abc")
    assert "| all | 2 |" in md and "| multi_agent | 2 |" in md and "unauthorized executed = 0 (got 0)" in md
