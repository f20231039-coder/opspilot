"""The `opspilot` MCP server: OpsPilot itself as tools for another agent (read-only).

Fixed at start to one tenant and one user (their TenantContext), so no tool takes a tenant or user:

- triage_ticket: classify a ticket (intent, severity, owner team, plan) without starting a run
- ask_knowledge: the version-aware knowledge answer, with citations
- get_run_status: a run's status, for runs this user may see (own runs; approvers and admins: the tenant's)

Starting runs and deciding approvals stay in the API, behind its role checks.
"""

import html

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel

from opspilot.agents.prompts import load_prompt
from opspilot.agents.state import Triage
from opspilot.agents.subgraphs.knowledge import KnowledgeDeps, build_knowledge_graph
from opspilot.knowledge.answer import KnowledgeAnswer
from opspilot.tenancy.context import TenantContext, role_at_least


class RunStatus(BaseModel):
    run_id: str
    status: str
    events: int
    last_event: str | None
    pending_tool: str | None


def create_opspilot_server(ctx: TenantContext, *, small, knowledge: KnowledgeDeps, manager) -> MCPServer:
    server = MCPServer("opspilot")
    graph = build_knowledge_graph(knowledge)

    @server.tool()
    def triage_ticket(ticket: str) -> Triage:
        """Classify a support ticket: intent, severity, owner team and a short plan. Starts no run."""
        return small.with_structured_output(Triage).invoke(
            [("system", load_prompt("triage")), ("human", f"<request>\n{html.escape(ticket, quote=False)}\n</request>")])

    @server.tool()
    def ask_knowledge(question: str, as_of: str | None = None) -> KnowledgeAnswer:
        """Answer from the knowledge base as of a date or version (default: latest), with citations."""
        state = graph.invoke({"question": question, "tenant": ctx.tenant_id, "as_of_raw": as_of})
        if state.get("error"):
            raise ToolError(state["error"])
        return state["answer"]

    @server.tool()
    def get_run_status(run_id: str) -> RunStatus:
        """Status of a run you started (approvers and admins: any run of your organisation)."""
        rec = manager.runs.get(run_id)
        if rec is None or rec.tenant != ctx.tenant_id or (
                rec.user_id != ctx.user_id and not role_at_least(ctx.role, "approver")):
            raise ToolError(f"run {run_id!r} not found")
        pending = rec.interrupt["proposal"]["tool"] if rec.status == "interrupted" and rec.interrupt else None
        return RunStatus(run_id=rec.run_id, status=rec.status, events=len(rec.events),
                         last_event=rec.events[-1]["event"] if rec.events else None, pending_tool=pending)

    return server
