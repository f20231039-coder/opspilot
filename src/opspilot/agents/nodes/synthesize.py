"""Synthesize: the final answer from the findings only, citing which finding each claim uses (strong model)."""

from pydantic import BaseModel, Field

from opspilot.agents.prompts import load_prompt
from opspilot.agents.state import RunState
from opspilot.security.spotlight import SPOTLIGHT_RULE, spotlight


class Synthesis(BaseModel):
    answer: str = Field(description="The answer, citing findings like [knowledge] or [data].")
    cited: list[str] = Field(default_factory=list, description="Finding names the answer relies on.")


def findings_block(findings: dict) -> str:
    parts = []
    for name, f in findings.items():
        content = f.get("content") if isinstance(f, dict) else None
        parts.append(f"[{name}]\n{content or spotlight(str(f), source=name)}")
    return "\n\n".join(parts) or "(no findings)"


def make_synthesize(strong):
    def synthesize(state: RunState) -> dict:
        notes = "\n".join(f"- {n}" for n in state.get("notes", [])) or "- none"
        user = (f"Request:\n{spotlight(state['question'], source='request')}\n\nRun notes:\n{notes}\n\n"
                f"Findings:\n{findings_block(state.get('findings', {}))}")
        if state.get("check_problems"):
            problems = "\n".join(f"- {p}" for p in state["check_problems"])
            user += f"\n\nYour previous answer failed these checks; fix them:\n{problems}"
        s: Synthesis = strong.with_structured_output(Synthesis).invoke(
            [("system", load_prompt("synthesize") + "\n" + SPOTLIGHT_RULE), ("human", user)])
        citations = []
        knowledge = state.get("findings", {}).get("knowledge")
        if "knowledge" in s.cited and isinstance(knowledge, dict) and isinstance(knowledge.get("raw"), dict):
            citations = list(knowledge["raw"].get("citations", []))
        return {"answer": s.answer, "citations": citations}
    return synthesize
