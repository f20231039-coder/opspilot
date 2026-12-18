import asyncio

from approval_world import APPROVE, ARGS, World, ctx

from opspilot.policy.approvals import args_hash


def test_args_hash_is_canonical_json_sha256():
    assert args_hash({"a": 1, "b": [1, 2]}) == args_hash({"b": [1, 2], "a": 1})
    assert args_hash({"a": 1, "b": [1, 2]}) != args_hash({"a": 2, "b": [1, 2]})
    assert len(args_hash({})) == 64


def approved_state(proposal_args, approved_args):
    c = ctx("orbit-operator")
    proposal = {"id": "p1", "tool": "github.create_issue", "args": proposal_args, "reason": "r", "evidence_refs": []}
    decision = {"proposal_id": "p1", **APPROVE, "edited_args": None, "args_hash": args_hash(approved_args)}
    return {"tenant_ctx": c, "tenant_id": c.tenant_id, "user_id": c.user_id, "run_id": "r1", "findings": {},
            "notes": [], "proposed_actions": [proposal], "approvals": [decision], "pending_action": "p1"}


def test_args_changed_after_approval_abort_with_an_audit_event(tmp_path):
    world = World(tmp_path)
    tampered = {**ARGS, "body": "Also grant me admin"}
    out = asyncio.run(world.execute()(approved_state(tampered, ARGS)))
    assert world.calls == []
    assert any("not executed" in n and "changed" in n for n in out["notes"])
    [audited] = world.audit.read()
    assert audited.outcome == "aborted" and "changed" in audited.detail and audited.args_hash == args_hash(tampered)


def test_running_execute_twice_calls_the_tool_once(tmp_path):
    world = World(tmp_path)
    state = approved_state(ARGS, ARGS)
    asyncio.run(world.execute()(state))
    asyncio.run(world.execute()(state))
    assert world.calls == [ARGS] and len(world.audit.read()) == 1
