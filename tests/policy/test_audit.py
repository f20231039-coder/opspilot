import json

from opspilot.policy.audit import AuditEvent, AuditLog

REQUIRED = {"ts", "tenant", "user", "run_id", "tool", "args_hash", "decision", "outcome"}


def event(proposal="p1", outcome="executed"):
    return AuditEvent(tenant="tenant_a", user="orbit-operator", run_id="r1", tool="github.create_issue",
                      args_hash="h", decision="approve", outcome=outcome, proposal_id=proposal, approver="orbit-approver")


def test_events_are_appended_as_jsonl_with_the_required_fields(tmp_path):
    path = tmp_path / "logs" / "audit.jsonl"
    log = AuditLog(path)
    log.write(event("p1"))
    log.write(event("p2", "rejected"))
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 2 and REQUIRED <= set(lines[0]) and lines[1]["outcome"] == "rejected"


def test_handled_proposals_survive_reopening_the_log(tmp_path):
    AuditLog(tmp_path / "audit.jsonl").write(event("p1"))
    reopened = AuditLog(tmp_path / "audit.jsonl")
    assert reopened.handled("p1") and not reopened.handled("p2")
    assert [e.proposal_id for e in reopened.read()] == ["p1"]
