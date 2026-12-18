"""Triage: intent, severity, owner team, as_of and an ordered plan (small model, structured output)."""

import html

from opspilot.agents.prompts import load_prompt
from opspilot.agents.state import RunState, Triage


def make_triage(small):
    def triage(state: RunState) -> dict:
        question = html.escape(state["question"], quote=False)
        t: Triage = small.with_structured_output(Triage).invoke(
            [("system", load_prompt("triage")), ("human", f"<request>\n{question}\n</request>")])
        return {"intent": t.intent, "severity": t.severity, "owner_team": t.owner_team, "as_of": t.as_of,
                "plan": t.plan}
    return triage
