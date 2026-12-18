"""Shared fixtures for the approval-flow tests: a real registry over the real tool and tenant
config, a recording GitHub stand-in, scripted models and a stand-in synthesis that shows the notes."""

import json

from langchain_core.tools import StructuredTool

from opspilot.agents.graph import ActionGate, AgentDeps, build_graph
from opspilot.agents.nodes.action_planner import ActionDraft, make_action_planner
from opspilot.agents.nodes.execute_tool import make_execute_tool
from opspilot.agents.state import NextStep, Triage
from opspilot.common.config import Settings
from opspilot.mcp_client.registry import Registry, load_specs
from opspilot.policy.approvals import args_hash
from opspilot.policy.audit import AuditLog
from opspilot.tenancy.context import TenantContext, load_tenants

TENANTS = load_tenants()
SANDBOX = "example-owner/opspilot-sandbox"
ARGS = {"method": "create", "owner": "example-owner", "repo": "opspilot-sandbox",
        "title": "Payments 5xx after 2.9.0", "body": "Error spike on /payments/authorize"}
APPROVE = {"decision": "approve", "approver_id": "orbit-approver", "seen_args_hash": args_hash(ARGS)}


def ctx(user: str, tenant: str = "tenant_a") -> TenantContext:
    cfg = TENANTS[tenant]
    role = next(u.role for u in cfg.demo_users if u.user_id == user)
    return TenantContext(tenant_id=tenant, user_id=user, role=role, config=cfg)


class Pins:
    def check(self, tool):
        return True


class Small:
    """Triage says action; the supervisor picks action until an action finding exists, then finishes."""

    def with_structured_output(self, schema):
        class Bound:
            def invoke(self, messages):
                if schema is Triage:
                    return Triage(intent="action", severity="sev2", owner_team="payments", plan=["file an issue"])
                done = "- action:" in str(messages[-1][1])
                return NextStep(next="finish" if done else "action", reason="r")
        return Bound()


class Strong:
    def __init__(self, tool="github.issue_write", args=ARGS):
        self.draft = ActionDraft(tool=tool, args_json=json.dumps(args), reason="track the incident",
                                 evidence_refs=["data"])
        self.calls = 0
        self.prompts: list = []

    def with_structured_output(self, schema):
        model = self

        class Bound:
            def invoke(self, messages):
                model.calls += 1
                model.prompts.append(messages)
                return model.draft
        return Bound()


class World:
    def __init__(self, tmp_path, strong=None, tools=None, settings=None):
        self.calls: list[dict] = []

        async def issue_write(**kwargs):
            self.calls.append(kwargs)
            return {"number": 7, "url": "https://github.com/example/sandbox/issues/7"}

        props = {k: {"type": "string"} for k in ("method", "owner", "repo", "title", "body")}
        tool = StructuredTool(name="github.issue_write", description="Create or update issue", coroutine=issue_write,
                              args_schema={"type": "object", "properties": props})
        self.registry = Registry(tools if tools is not None else [tool], load_specs(), TENANTS, Pins())
        self.audit = AuditLog(tmp_path / "audit.jsonl")
        self.settings = settings or Settings()
        self.settings.github.sandbox_repo = self.settings.github.sandbox_repo or SANDBOX
        self.strong = strong or Strong()

    def execute(self):
        return make_execute_tool(self.registry, self.audit, self.settings)

    def graph(self, checkpointer):
        def show_notes(state):
            return {"answer": " | ".join(state.get("notes", [])) or "done"}

        def unused(state):
            raise AssertionError("not expected in this flow")

        deps = AgentDeps(small=Small(), settings=self.settings, knowledge=unused, data=unused,
                         action=make_action_planner(self.registry, self.strong, self.settings),
                         synthesize=show_notes, abstain=lambda s: {"answer": "abstained"},
                         action_gate=ActionGate.build(self.registry, self.audit, self.settings))
        return build_graph(deps, checkpointer=checkpointer)

