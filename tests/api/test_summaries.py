from opspilot.api.summaries import step_summary


def test_guard_summary_says_whether_the_ticket_was_flagged():
    assert step_summary("input_guard", {"needs_review": False}) == "No hidden instructions found"
    assert step_summary("input_guard", {"needs_review": True}) == "Flagged: the ticket tries to instruct the agents"


def test_triage_summary_joins_intent_severity_and_team():
    assert step_summary("triage", {"intent": "bug", "severity": "high", "owner_team": "payments"}) == \
        "bug · high urgency · payments team"
    assert step_summary("triage", {"intent": "question"}) == "question"


def test_knowledge_summary_counts_passages_and_names_the_newest_version():
    raw = {"citations": [{"version": "2.x"}, {"version": "1.10"}, {"version": None}]}
    assert step_summary("knowledge", {"findings": {"knowledge": {"raw": raw, "error": None}}}) == \
        "3 passages used, newest v2.x"
    assert step_summary("knowledge", {"findings": {"knowledge": {"raw": None, "error": "down"}}}) == \
        "Could not reach the docs"


def test_data_summary_counts_rows():
    assert step_summary("data", {"findings": {"data": {"raw": {"rows": [{}, {}, {}]}, "error": None}}}) == \
        "3 rows returned (read-only query)"
    assert step_summary("data", {"findings": {"data": {"raw": None, "error": "bad sql"}}}) == "Query failed"


def test_action_summary_names_the_proposed_tool_or_the_reason_for_none():
    update = {"pending_action": "p-1", "proposed_actions": [{"id": "p-1", "tool": "github.issue_write"}]}
    assert step_summary("action", update) == "Wants to run github.issue_write"
    assert step_summary("action", {"pending_action": None, "notes": ["Nothing to do."]}) == "Nothing to do."


def test_execute_summary_reports_done_or_the_error():
    ok = {"findings": {"action": {"raw": {"number": 3}, "error": None}}}
    assert step_summary("execute_tool", ok) == "Done"
    bad = {"findings": {"action": {"raw": None, "error": "no sandbox"}}}
    assert step_summary("execute_tool", bad) == "no sandbox"


def test_grounding_summary_and_silent_nodes():
    assert step_summary("grounding_check", {"grounded": True}) == "Answer checked against its sources"
    assert step_summary("grounding_check", {"grounded": False}) is None
    assert step_summary("supervisor", {"next_agent": "data"}) is None
    assert step_summary("triage", None) is None


def test_summaries_are_short():
    long = {"pending_action": None, "notes": ["x" * 500]}
    assert len(step_summary("action", long)) <= 120
