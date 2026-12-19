"""The supervisor graph: input_guard -> triage -> supervisor <-> specialists -> synthesize | abstain.

Specialist nodes (knowledge, data, action), synthesis and abstain are injected through AgentDeps so
each can be built and tested on its own. A run that exceeds its cost cap stops and synthesizes
what it has, with a note saying the answer is partial.
"""

import inspect
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from opspilot.agents.nodes.approval import approval, approval_route, make_reject_recorder
from opspilot.agents.nodes.execute_tool import execute_route, make_execute_tool
from opspilot.agents.nodes.input_guard import input_guard
from opspilot.agents.nodes.policy_check import make_policy_check, policy_route
from opspilot.agents.nodes.triage import make_triage
from opspilot.agents.state import RunState
from opspilot.agents.supervisor import make_supervisor
from opspilot.common.config import Settings, get_settings
from opspilot.common.cost import CostCapExceeded
from opspilot.policy.audit import AuditLog

Node = Callable[[RunState], dict]
PARTIAL = "Partial answer: the run reached its cost cap before finishing."


@dataclass
class ActionGate:
    """The approval-gated path after the action planner: policy_check -> approval -> execute_tool
    (or -> rejected). Build it with ActionGate.build so the nodes share one registry and audit log."""
    policy_check: Node
    approval: Node
    rejected: Node
    execute: Node

    @classmethod
    def build(cls, registry, audit: AuditLog, settings: Settings) -> "ActionGate":
        return cls(policy_check=make_policy_check(registry, audit, settings), approval=approval,
                   rejected=make_reject_recorder(audit), execute=make_execute_tool(registry, audit, settings))


@dataclass
class AgentDeps:
    small: Any
    knowledge: Node
    data: Node
    action: Node
    synthesize: Node
    abstain: Node
    settings: Settings = field(default_factory=get_settings)
    grounding: Node | None = None  # grounding + output check after synthesize; None = answer as written
    action_gate: ActionGate | None = None  # None: the action node's result goes straight back to the supervisor


def _stopped(state: RunState) -> dict:
    return {"stop": "cost_cap", "next_agent": "finish", "notes": list(state.get("notes", [])) + [PARTIAL]}


def _capped(node: Node) -> Node:
    """Run a node (sync or async); if it exceeds the cost cap, record the stop instead of failing the run."""
    if inspect.iscoroutinefunction(node):
        async def run_async(state: RunState) -> dict:
            try:
                return await node(state)
            except CostCapExceeded:
                return _stopped(state)
        return run_async

    def run(state: RunState) -> dict:
        try:
            return node(state)
        except CostCapExceeded:
            return _stopped(state)
    return run


def build_graph(deps: AgentDeps, checkpointer) -> CompiledStateGraph:
    g = StateGraph(RunState)
    g.add_node("input_guard", input_guard)
    g.add_node("triage", _capped(make_triage(deps.small)))
    g.add_node("supervisor", _capped(make_supervisor(deps.small, deps.settings)))
    for name in ("knowledge", "data", "action"):
        g.add_node(name, _capped(getattr(deps, name)))
    g.add_node("synthesize", deps.synthesize)
    g.add_node("abstain", deps.abstain)
    if deps.grounding:
        g.add_node("grounding_check", deps.grounding)

    g.add_edge(START, "input_guard")
    g.add_edge("input_guard", "triage")
    g.add_conditional_edges("triage", lambda s: "synthesize" if s.get("stop") else
                            "abstain" if s.get("intent") == "out_of_scope" else "supervisor",
                            ["abstain", "supervisor", "synthesize"])
    g.add_conditional_edges("supervisor", lambda s: "synthesize" if s.get("next_agent") == "finish" else s["next_agent"],
                            ["knowledge", "data", "action", "synthesize"])
    g.add_conditional_edges("knowledge", knowledge_route, ["abstain", "supervisor"])
    g.add_edge("data", "supervisor")
    if deps.action_gate:
        g.add_node("policy_check", deps.action_gate.policy_check)
        g.add_node("approval", deps.action_gate.approval)
        g.add_node("rejected", deps.action_gate.rejected)
        g.add_node("execute_tool", deps.action_gate.execute)
        g.add_conditional_edges("action", lambda s: "policy_check" if s.get("pending_action") else "supervisor",
                                ["policy_check", "supervisor"])
        g.add_conditional_edges("policy_check", policy_route, ["approval", "synthesize"])
        g.add_conditional_edges("approval", approval_route, ["rejected", "execute_tool"])
        g.add_edge("rejected", "synthesize")
        g.add_conditional_edges("execute_tool", execute_route, ["supervisor", "synthesize"])
    else:
        g.add_edge("action", "supervisor")
    if deps.grounding:
        g.add_edge("synthesize", "grounding_check")
        g.add_conditional_edges("grounding_check", lambda s: END if s.get("grounded") else
                                "abstain" if s.get("abstain_reason") else "synthesize", ["synthesize", "abstain", END])
    else:
        g.add_edge("synthesize", END)
    g.add_edge("abstain", END)
    return g.compile(checkpointer=checkpointer)


def knowledge_route(state) -> str:
    """An as-of the knowledge base cannot use ends the run with a clear refusal, never a guess."""
    return "abstain" if state.get("abstain_reason") == "invalid_as_of" else "supervisor"
