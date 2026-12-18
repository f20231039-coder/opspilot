"""Version-resolved evidence -> a cited answer (or an abstention) from a chat model."""

import html
import re
from functools import cache
from importlib import resources

from pydantic import BaseModel, Field

from opspilot.common.contracts import Citation
from opspilot.knowledge.resolve import ResolvedEvidence, citation_for, status_note


class KnowledgeAnswer(BaseModel):
    answer: str
    citations: list[Citation]
    history: list[str]
    abstained: bool


class _Draft(BaseModel):
    answer: str = Field(description="The answer, citing evidence ids like [E1].")
    cited: list[str] = Field(default_factory=list, description="Evidence ids cited, e.g. ['E1', 'E3'].")
    abstain: bool = Field(default=False, description="True when the evidence does not answer the question.")


NO_EVIDENCE = "I could not find anything in the knowledge base that answers this."


@cache
def load_prompt() -> str:
    return resources.files("opspilot.agents.prompts").joinpath("knowledge_answer.md").read_text(encoding="utf-8")


def evidence_block(evidence: ResolvedEvidence) -> str:
    parts = []
    for i, r in enumerate(evidence.chunks, 1):
        d = r.document
        attrs = {"id": f"E{i}", "source": d.source, "title": d.title, "version": d.version or "",
                 "issued": d.issue_date.isoformat() if d.issue_date else "", "status": str(d.status)}
        note = status_note(d)
        if note:
            attrs["status_note"] = note
        attr_text = " ".join(f'{k}="{html.escape(str(v), quote=True)}"' for k, v in attrs.items())
        parts.append(f"<evidence {attr_text}>\n{html.escape(r.chunk.text, quote=False)}\n</evidence>")
    return "\n".join(parts)


_MARK = re.compile(r"\[\s*(E\d+(?:\s*,\s*E\d+)*)\s*\]")


def cited_ids(draft: _Draft) -> list[str]:
    """Ids the answer text actually marks ([E1], [E1, E3]); the separate `cited` list only when there are none,
    so evidence the model listed but did not use in the answer is not cited."""
    inline = [i.strip() for group in _MARK.findall(draft.answer) for i in group.split(",")]
    return list(dict.fromkeys(inline or [c.strip("[] ") for c in draft.cited]))


def compose_answer(question: str, evidence: ResolvedEvidence, *, model, as_of: str | None = None) -> KnowledgeAnswer:
    if not evidence.chunks:
        return KnowledgeAnswer(answer=NO_EVIDENCE, citations=[], history=list(evidence.notes), abstained=True)
    history = "\n".join(f"- {n}" for n in evidence.notes) or "- none"
    user = (f"Question: {question}\nAs of: {as_of or 'latest'}\n\nHistory notes:\n{history}\n\n"
            f"Evidence:\n{evidence_block(evidence)}")
    draft: _Draft = model.with_structured_output(_Draft).invoke([("system", load_prompt()), ("human", user)])
    by_id = {f"E{i}": r for i, r in enumerate(evidence.chunks, 1)}
    cited = [by_id[c] for c in cited_ids(draft) if c in by_id]
    if draft.abstain or not cited:
        return KnowledgeAnswer(answer=draft.answer or NO_EVIDENCE, citations=[], history=list(evidence.notes),
                               abstained=True)
    return KnowledgeAnswer(answer=draft.answer, citations=[citation_for(r, None) for r in cited],
                           history=list(evidence.notes), abstained=False)
