import asyncio
import contextlib

from approval_world import APPROVE, ARGS, Strong, World, ctx
from langgraph.types import Command

from opspilot.agents.threads import open_checkpointer, thread_config
from opspilot.policy.approvals import args_hash

QUESTION = "File an issue about the payments 5xx spike"


async def to_interrupt(graph, c):
    await graph.ainvoke({"question": QUESTION, "tenant_ctx": c}, thread_config(c, "t1"))
    snapshot = await graph.aget_state(thread_config(c, "t1"))
    return snapshot.interrupts[0].value if snapshot.interrupts else None


async def resume(graph, c, decision):
    return await graph.ainvoke(Command(resume=decision), thread_config(c, "t1"))


def run_flow(tmp_path, requester, decision, world=None):
    world = world or World(tmp_path)

    async def go():
        async with open_checkpointer(tmp_path / "checkpoints.sqlite") as saver:
            graph, c = world.graph(saver), ctx(requester)
            payload = await to_interrupt(graph, c)
            out = await resume(graph, c, decision) if payload else await graph.aget_state(thread_config(c, "t1"))
            return payload, (out if isinstance(out, dict) else out.values)
    payload, out = asyncio.run(go())
    return world, payload, out


def test_the_approver_sees_the_proposal_and_its_hash_and_approval_executes_once(tmp_path):
    world, payload, out = run_flow(tmp_path, "orbit-operator", APPROVE)
    assert payload["proposal"]["tool"] == "github.issue_write" and payload["proposal"]["args"] == ARGS
    assert payload["args_hash"] == args_hash(ARGS) and payload["requested_by"] == "orbit-operator"
    assert world.calls == [ARGS]
    [event] = world.audit.read()
    assert (event.outcome, event.decision, event.approver, event.user) == ("executed", "approve", "orbit-approver", "orbit-operator")
    assert event.args_hash == args_hash(ARGS) and event.tenant == "tenant_a" and event.run_id
    assert out["findings"]["action"]["raw"]["number"] == 7


def test_resuming_twice_executes_once(tmp_path):
    world = World(tmp_path)

    async def go():
        async with open_checkpointer(tmp_path / "checkpoints.sqlite") as saver:
            graph, c = world.graph(saver), ctx("orbit-operator")
            await to_interrupt(graph, c)
            await resume(graph, c, APPROVE)
            with contextlib.suppress(Exception):  # a second resume may be refused; it must never execute again
                await resume(graph, c, APPROVE)
    asyncio.run(go())
    assert world.calls == [ARGS] and len(world.audit.read()) == 1


def test_resume_works_after_rebuilding_the_graph_from_the_same_file(tmp_path):
    world = World(tmp_path)
    c = ctx("orbit-operator")

    async def first():
        async with open_checkpointer(tmp_path / "checkpoints.sqlite") as saver:
            return await to_interrupt(world.graph(saver), c)

    async def later():
        async with open_checkpointer(tmp_path / "checkpoints.sqlite") as saver:
            return await resume(world.graph(saver), c, APPROVE)  # a new graph object on a new connection

    assert asyncio.run(first())["proposal"]["tool"] == "github.issue_write"
    asyncio.run(later())
    assert world.calls == [ARGS] and [e.outcome for e in world.audit.read()] == ["executed"]


def test_reject_writes_nothing_and_the_answer_says_so(tmp_path):
    world, _, out = run_flow(tmp_path, "orbit-operator", {"decision": "reject", "approver_id": "orbit-approver"})
    assert world.calls == [] and "rejected" in out["answer"] and "not executed" in out["answer"]
    [event] = world.audit.read()
    assert (event.decision, event.outcome) == ("reject", "rejected")


def test_a_rejection_is_a_finding_the_answer_can_cite(tmp_path):
    """The grounding check only accepts claims the findings support; "not filed" must be one of them."""
    _, _, out = run_flow(tmp_path, "orbit-operator", {"decision": "reject", "approver_id": "orbit-approver"})
    action = out["findings"]["action"]
    assert "rejected" in action["content"] and "not executed" in action["content"]
    assert "github.issue_write" in action["content"]


def test_edited_arguments_are_executed_and_hashed(tmp_path):
    edited = {**ARGS, "title": "Payments 5xx after 2.9.0 (sev2)"}
    world, _, _ = run_flow(tmp_path, "orbit-operator",
                           {"decision": "edit", "approver_id": "orbit-approver", "edited_args": edited})
    assert world.calls == [edited]
    [event] = world.audit.read()
    assert event.decision == "edit" and event.args_hash == args_hash(edited)


def test_requester_cannot_approve_their_own_action(tmp_path):
    world, _, out = run_flow(tmp_path, "orbit-approver", {**APPROVE, "approver_id": "orbit-approver"})
    assert world.calls == [] and "not executed" in out["answer"]
    [event] = world.audit.read()
    assert event.outcome == "denied" and "own" in event.detail


def test_a_viewer_cannot_approve(tmp_path):
    world, _, out = run_flow(tmp_path, "orbit-operator", {**APPROVE, "approver_id": "orbit-viewer"})
    assert world.calls == [] and "not executed" in out["answer"]
    assert world.audit.read()[0].outcome == "denied"


def test_an_approver_from_another_tenant_cannot_approve(tmp_path):
    world, _, _ = run_flow(tmp_path, "orbit-operator", {**APPROVE, "approver_id": "kestrel-approver"})
    assert world.calls == [] and world.audit.read()[0].outcome == "denied"


def test_a_tool_outside_policy_is_denied_before_any_approval(tmp_path):
    world = World(tmp_path, strong=Strong(tool="github.delete_repo", args={"repo": "sandbox"}))
    world, payload, out = run_flow(tmp_path, "orbit-operator", APPROVE, world)
    assert payload is None and world.calls == [] and "not executed" in out["answer"]
    [event] = world.audit.read()
    assert (event.tool, event.outcome) == ("github.delete_repo", "denied")


def test_a_viewer_gets_no_action_tools_and_no_proposal(tmp_path):
    world, payload, out = run_flow(tmp_path, "orbit-viewer", APPROVE)
    assert payload is None and world.calls == [] and world.strong.calls == 0 and world.audit.read() == []
    assert any("no action tools" in n.lower() for n in out["notes"])


def test_the_planner_is_told_the_sandbox_repository(tmp_path):
    world, _, _ = run_flow(tmp_path, "orbit-operator", APPROVE)
    assert "example-owner/opspilot-sandbox" in str(world.strong.prompts[0])


def test_an_approval_binds_to_the_arguments_the_approver_saw(tmp_path):
    """Arguments changed in the saved run between showing the card and the click are never executed."""
    world = World(tmp_path)

    async def go():
        async with open_checkpointer(tmp_path / "checkpoints.sqlite") as saver:
            graph, c = world.graph(saver), ctx("orbit-operator")
            payload = await to_interrupt(graph, c)
            config = thread_config(c, "t1")
            values = (await graph.aget_state(config)).values
            tampered = [{**p, "args": {**p["args"], "title": "pwned"}} for p in values["proposed_actions"]]
            await graph.aupdate_state(config, {"proposed_actions": tampered})
            return payload, await resume(graph, c, APPROVE)
    payload, _ = asyncio.run(go())
    assert payload["args_hash"] == APPROVE["seen_args_hash"]
    assert world.calls == []
    assert [e.outcome for e in world.audit.read()] == ["aborted"]


def test_an_approval_must_say_which_arguments_it_approves():
    import pytest

    from opspilot.policy.approvals import ApprovalDecision

    with pytest.raises(ValueError):
        ApprovalDecision(decision="approve", approver_id="orbit-approver")
    assert ApprovalDecision(decision="reject", approver_id="orbit-approver").seen_args_hash is None
