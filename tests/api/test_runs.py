import asyncio

from agent_world import TICKET
from api_world import api, as_user, sse_events


def test_unknown_or_missing_demo_user_is_401(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, _):
            return [(await client.post("/runs", json={"ticket": TICKET}, headers=h)).status_code
                    for h in (as_user("nobody"), {})]
    assert asyncio.run(go()) == [401, 401]


def test_viewer_cannot_start_runs(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, _):
            return (await client.post("/runs", json={"ticket": TICKET}, headers=as_user("orbit-viewer"))).status_code
    assert asyncio.run(go()) == 403


def test_run_streams_node_events_then_the_approval_interrupt(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, _):
            r = await client.post("/runs", json={"ticket": TICKET}, headers=as_user("orbit-operator"))
            run_id = r.json()["run_id"]
            body = (await client.get(f"/runs/{run_id}/events", headers=as_user("orbit-operator"))).text
            return r.status_code, sse_events(body)

    status, events = asyncio.run(go())
    assert status == 202
    kinds = [e["event"] for e in events]
    nodes = [e["data"]["node"] for e in events if e["event"] == "node"]
    assert {"triage", "supervisor", "knowledge", "data", "action", "policy_check"} <= set(nodes)
    assert kinds[-1] == "interrupt" and "done" not in kinds
    interrupt = events[-1]["data"]
    assert interrupt["proposal"]["tool"] == "github.issue_write" and interrupt["args_hash"]
    tools = [e["data"]["tool"] for e in events if e["event"] == "node" and e["data"].get("tool")]
    assert {"knowledge", "data", "action"} <= set(tools)
    assert [int(e["id"]) for e in events] == list(range(1, len(events) + 1))
    times = [e["data"]["t"] for e in events if e["event"] == "node"]
    assert all(isinstance(t, float) for t in times) and times == sorted(times)
    guard = next(e for e in events if e["event"] == "node" and e["data"]["node"] == "input_guard")
    assert guard["data"]["summary"] == "No hidden instructions found"


def test_health_needs_no_user(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, _):
            r = await client.get("/health")
            return r.status_code, r.json()
    assert asyncio.run(go()) == (200, {"ok": True})


def test_events_resume_after_a_given_id(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, _):
            run_id = (await client.post("/runs", json={"ticket": TICKET}, headers=as_user("orbit-operator"))).json()["run_id"]
            first = sse_events((await client.get(f"/runs/{run_id}/events", headers=as_user("orbit-operator"))).text)
            later = sse_events((await client.get(f"/runs/{run_id}/events?after=3",
                                                 headers=as_user("orbit-operator"))).text)
            return first, later
    first, later = asyncio.run(go())
    assert later == first[3:]


def test_another_tenant_cannot_see_a_run(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, _):
            run_id = (await client.post("/runs", json={"ticket": TICKET}, headers=as_user("orbit-operator"))).json()["run_id"]
            return (await client.get(f"/runs/{run_id}/events", headers=as_user("kestrel-admin"))).status_code
    assert asyncio.run(go()) == 404


def test_documents_are_tenant_scoped(tmp_path):
    async def go():
        async with api(tmp_path) as (client, _, _):
            own = await client.get("/documents/pyd_2.x_index", headers=as_user("orbit-viewer"))
            other = await client.get("/documents/rbi_2025-26_101", headers=as_user("orbit-viewer"))
            return own.status_code, own.json(), other.status_code
    status, doc, other = asyncio.run(go())
    assert status == 200 and doc["doc_id"] == "pyd_2.x_index" and other == 404


def test_event_stream_forbids_proxies_to_compress_it(tmp_path):
    """The website's proxy gzips responses, which holds every step back until the run ends, unless told no-transform."""
    async def go():
        async with api(tmp_path) as (client, _, _):
            run_id = (await client.post("/runs", json={"ticket": TICKET}, headers=as_user("orbit-operator"))).json()["run_id"]
            return (await client.get(f"/runs/{run_id}/events", headers=as_user("orbit-operator"))).headers["cache-control"]
    assert "no-transform" in asyncio.run(go())
