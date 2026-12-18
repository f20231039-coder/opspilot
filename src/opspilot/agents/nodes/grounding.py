"""Grounding and output checks on the synthesized answer; failures go back to synthesize (with the
problems) up to settings.agents.synthesis_retries times, then the run abstains."""

from pydantic import BaseModel

from opspilot.agents.nodes.synthesize import findings_block
from opspilot.agents.prompts import load_prompt
from opspilot.agents.state import RunState
from opspilot.security.output_check import output_check
from opspilot.security.spotlight import SPOTLIGHT_RULE, spotlight


class SentenceSupport(BaseModel):
    sentence: str
    supported: bool


class Grounding(BaseModel):
    sentences: list[SentenceSupport]


def make_grounding_check(small, settings):
    limit = settings.agents.synthesis_retries

    def grounding_check(state: RunState) -> dict:
        answer = state.get("answer", "")
        urls = [c.get("url", "") for c in state.get("citations", []) if isinstance(c, dict)]
        problems = output_check(answer, allowed_urls=urls)
        user = (f"Answer:\n{spotlight(answer, source='answer')}\n\n"
                f"Findings:\n{findings_block(state.get('findings', {}))}")
        g: Grounding = small.with_structured_output(Grounding).invoke(
            [("system", load_prompt("grounding") + "\n" + SPOTLIGHT_RULE), ("human", user)])
        problems += [f"not supported by the findings: {s.sentence}" for s in g.sentences if not s.supported]
        if not problems:
            return {"grounded": True, "check_problems": []}
        retries = state.get("retries", 0)
        if retries >= limit:
            return {"grounded": False, "check_problems": problems, "abstain_reason": "ungrounded"}
        return {"grounded": False, "check_problems": problems, "retries": retries + 1}

    return grounding_check
