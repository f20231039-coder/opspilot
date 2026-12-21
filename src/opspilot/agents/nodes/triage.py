"""Triage: intent, severity, owner team, as_of and an ordered plan (small model, structured output)."""

import html

from opspilot.agents.prompts import load_prompt
from opspilot.agents.state import RunState, Triage


def make_triage(small):
    def triage(state: RunState) -> dict:
        question = html.escape(state["question"], quote=False)
        ctx = state.get("tenant_ctx")
        company = ""
        if ctx is not None:  # what this company's documents and data cover, so in-scope questions are not refused
            cfg = ctx.config
            company = (f"Company: {cfg.display_name}\nKnowledge base: {cfg.scope or 'company documents'}\n"
                       f"Database tables: {', '.join(cfg.sql_tables) or 'none'}\n\n")
        t: Triage = small.with_structured_output(Triage).invoke(
            [("system", load_prompt("triage")), ("human", f"{company}<request>\n{question}\n</request>")])
        return {"intent": t.intent, "severity": t.severity, "owner_team": t.owner_team, "as_of": state.get("as_of") or t.as_of,
                "as_of_extracted": not state.get("as_of") and bool(t.as_of), "plan": t.plan}
    return triage
