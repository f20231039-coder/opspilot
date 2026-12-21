import asyncio
import time

from agent_world import ISSUE, TICKET
from api_world import api, as_user, sse_events


def approve(events):
    """The approval the card shows: decision plus the hash of the arguments that were displayed."""
    return {"decision": "approve", "args_hash": events[-1]["data"]["args_hash"]}


async def paused_run(client, user="orbit-operator"):
    run_id = (await client.post("/runs", json={"ticket": TICKET}, headers=as_user(user))).json()["run_id"]
    events = sse_events((await client.get(f"/runs/{run_id}/events", headers=as_user(user))).text)
    return run_id, events


def test_approver_sees_the_tenant_queue_operator_sees_own_viewer_nothing(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, _):
            run_id, _ = await paused_run(client)
            queues = {u: (await client.get("/approvals", headers=as_user(u))).json()
                      for u in ("orbit-approver", "orbit-operator", "orbit-viewer", "kestrel-approver")}
            return run_id, queues
    run_id, q = asyncio.run(go())
    [item] = q["orbit-approver"]
    assert item["run_id"] == run_id and item["tool"] == "github.issue_write" and item["args"] == ISSUE
    assert item["requested_by"] == "orbit-operator" and item["args_hash"]
    assert q["orbit-operator"] == q["orbit-approver"]
    assert q["orbit-viewer"] == [] and q["kestrel-approver"] == []


def test_viewer_and_operator_cannot_decide(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, _):
            _, events = await paused_run(client)
            pid = events[-1]["data"]["proposal"]["id"]
            return [(await client.post(f"/approvals/{pid}", json=approve(events), headers=as_user(u))).status_code
                    for u in ("orbit-viewer", "orbit-operator")]
    assert asyncio.run(go()) == [403, 403]


def test_approval_resumes_the_run_to_an_answer(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, runtimes):
            run_id, events = await paused_run(client)
            pid = events[-1]["data"]["proposal"]["id"]
            r = await client.post(f"/approvals/{pid}", json=approve(events), headers=as_user("orbit-approver"))
            rest = sse_events((await client.get(f"/runs/{run_id}/events?after={events[-1]['id']}",
                                                headers=as_user("orbit-operator"))).text)
            queue = (await client.get("/approvals", headers=as_user("orbit-approver"))).json()
            return r, rest, queue, runtimes["tenant_a"].audit.read()

    r, rest, queue, audit = asyncio.run(go())
    assert r.status_code == 202
    assert rest[-1]["event"] == "done" and "2.9.0" in rest[-1]["data"]["answer"] and rest[-1]["data"]["grounded"]
    done = rest[-1]["data"]
    assert done["elapsed_s"] >= 0 and isinstance(done["model"], str) and done["cost_usd"] >= 0
    assert set(done["tokens"]) == {"input", "output"}
    assert "execute_tool" in [e["data"]["node"] for e in rest if e["event"] == "node"]
    assert queue == []
    [event] = audit
    assert (event.outcome, event.approver) == ("executed", "orbit-approver")


def test_the_approver_is_the_caller_not_the_body(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, runtimes):
            run_id, events = await paused_run(client)
            pid = events[-1]["data"]["proposal"]["id"]
            await client.post(f"/approvals/{pid}", json={"decision": "reject", "approver_id": "orbit-admin"},
                              headers=as_user("orbit-approver"))
            rest = sse_events((await client.get(f"/runs/{run_id}/events?after={events[-1]['id']}",
                                                headers=as_user("orbit-operator"))).text)
            return rest, runtimes["tenant_a"].audit.read()
    rest, audit = asyncio.run(go())
    assert rest[-1]["event"] == "done"
    [event] = audit
    assert (event.outcome, event.approver) == ("rejected", "orbit-approver")


def test_unknown_or_other_tenant_proposal_is_404(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, _):
            _, events = await paused_run(client)
            pid = events[-1]["data"]["proposal"]["id"]
            other = await client.post(f"/approvals/{pid}", json=approve(events), headers=as_user("kestrel-approver"))
            missing = await client.post("/approvals/nope", json=approve(events), headers=as_user("orbit-approver"))
            return other.status_code, missing.status_code
    assert asyncio.run(go()) == (404, 404)


def test_an_approval_must_carry_the_hash_shown_and_a_stale_hash_executes_nothing(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, runtimes):
            run_id, events = await paused_run(client)
            pid = events[-1]["data"]["proposal"]["id"]
            bare = await client.post(f"/approvals/{pid}", json={"decision": "approve"}, headers=as_user("orbit-approver"))
            stale = await client.post(f"/approvals/{pid}", json={"decision": "approve", "args_hash": "0" * 64},
                                      headers=as_user("orbit-approver"))
            rest = sse_events((await client.get(f"/runs/{run_id}/events?after={events[-1]['id']}",
                                                headers=as_user("orbit-operator"))).text)
            return bare.status_code, stale.status_code, rest, runtimes["tenant_a"].audit.read()
    bare, stale, rest, audit = asyncio.run(go())
    assert bare == 422 and stale == 202 and rest[-1]["event"] == "done"
    [event] = audit
    assert event.outcome == "aborted"


def test_time_spent_waiting_for_the_approver_is_not_run_time(tmp_path, monkeypatch):
    from opspilot.api import runs

    clock = [time.monotonic()]  # RunRecord.started reads the real clock
    monkeypatch.setattr(runs.time, "monotonic", lambda: clock[0])

    async def go():
        async with api(tmp_path) as (client, _, _):
            run_id, events = await paused_run(client)
            clock[0] += 3600  # the approver takes an hour to decide
            pid = events[-1]["data"]["proposal"]["id"]
            await client.post(f"/approvals/{pid}", json=approve(events), headers=as_user("orbit-approver"))
            return sse_events((await client.get(f"/runs/{run_id}/events?after={events[-1]['id']}",
                                                headers=as_user("orbit-operator"))).text)

    rest = asyncio.run(go())
    assert rest[-1]["data"]["elapsed_s"] < 60
    assert all(e["data"]["t"] < 60 for e in rest if e["event"] == "node")
