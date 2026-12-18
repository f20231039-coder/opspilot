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
from opspilot.policy.audit import AuditLog
from opspilot.tenancy.context import TenantContext, load_tenants

TENANTS = load_tenants()
ARGS = {"title": "Payments 5xx after 2.9.0", "body": "Error spike on /payments/authorize"}
APPROVE = {"decision": "approve", "approver_id": "orbit-approver"}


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
    def __init__(self, tool="github.create_issue", args=ARGS):
        self.draft = ActionDraft(tool=tool, args_json=json.dumps(args), reason="track the incident",
                                 evidence_refs=["data"])
        self.calls = 0

    def with_structured_output(self, schema):
        model = self

        class Bound:
            def invoke(self, messages):
                model.calls += 1
                return model.draft
        return Bound()


class World:
    def __init__(self, tmp_path, strong=None):
        self.calls: list[dict] = []

        async def create_issue(**kwargs):
            self.calls.append(kwargs)
            return {"number": 7, "url": "https://github.com/example/sandbox/issues/7"}

        tool = StructuredTool(name="github.create_issue", description="Create a GitHub issue", coroutine=create_issue,
                              args_schema={"type": "object", "properties": {"title": {"type": "string"},
                                                                            "body": {"type": "string"}}})
        self.registry = Registry([tool], load_specs(), TENANTS, Pins())
        self.audit = AuditLog(tmp_path / "audit.jsonl")
        self.settings = Settings()
        self.strong = strong or Strong()

    def execute(self):
        return make_execute_tool(self.registry, self.audit, self.settings)

    def graph(self, checkpointer):
        def show_notes(state):
            return {"answer": " | ".join(state.get("notes", [])) or "done"}

        def unused(state):
            raise AssertionError("not expected in this flow")

        deps = AgentDeps(small=Small(), settings=self.settings, knowledge=unused, data=unused,
                         action=make_action_planner(self.registry, self.strong),
                         synthesize=show_notes, abstain=lambda s: {"answer": "abstained"},
                         action_gate=ActionGate.build(self.registry, self.audit, self.settings))
        return build_graph(deps, checkpointer=checkpointer)
