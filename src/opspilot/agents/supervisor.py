"""Supervisor: pick the next specialist from the plan and findings, or finish.

Stops at settings.agents.max_steps or when the run hit its cost cap; a choice outside the
specialists the triage intent allows is coerced to "finish" (with a note).
"""

import html
import json

from opspilot.agents.prompts import load_prompt
from opspilot.agents.state import ALLOWED_AGENTS, NextStep, RunState
from opspilot.security.spotlight import SPOTLIGHT_RULE, spotlight


def _findings_text(findings: dict) -> str:
    """Only the spotlighted content of each finding reaches the prompt, never raw tool output."""
    if not findings:
        return "none yet"
    parts = []
    for agent, finding in findings.items():
        content = finding.get("content") if isinstance(finding, dict) else None
        parts.append(f"- {agent}:\n{content or spotlight(json.dumps(finding, default=str), source=agent)}")
    return "\n".join(parts)


def make_supervisor(small, settings):
    max_steps = settings.agents.max_steps

    def supervisor(state: RunState) -> dict:
        notes = list(state.get("notes", []))
        if state.get("stop"):
            return {"next_agent": "finish"}
        if state.get("steps", 0) >= max_steps:
            return {"next_agent": "finish", "notes": notes + [f"Stopped after {max_steps} steps."]}
        plan = "\n".join(f"{i}. {p}" for i, p in enumerate(state.get("plan", []), 1)) or "(no plan)"
        allowed = ALLOWED_AGENTS.get(state.get("intent", ""), set())
        user = (f"<request>\n{html.escape(state['question'], quote=False)}\n</request>\n\nIntent: {state.get('intent')}\n"
                f"Plan:\n{plan}\n\nAvailable specialists: {', '.join(sorted(allowed)) or 'none'}\n\n"
                f"Findings so far:\n{_findings_text(state.get('findings', {}))}")
        step: NextStep = small.with_structured_output(NextStep).invoke(
            [("system", load_prompt("supervisor") + "\n" + SPOTLIGHT_RULE), ("human", user)])
        update = {"steps": state.get("steps", 0) + 1, "next_agent": step.next}
        if step.next != "finish" and step.next not in allowed:
            note = (f"Supervisor chose {step.next!r}, which is not in the plan for a {state.get('intent')} request; "
                    "finished instead.")
            update.update(next_agent="finish", notes=notes + [note])
        return update

    return supervisor
