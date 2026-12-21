"""Version-resolved evidence -> a cited answer (or an abstention) from a chat model."""

import html
import re
from functools import cache
from importlib import resources

from pydantic import BaseModel, Field

from opspilot.common.contracts import Citation
from opspilot.knowledge.resolve import ResolvedEvidence, citation_for, status_note
from opspilot.security.scan import clean_untrusted


class KnowledgeAnswer(BaseModel):
    answer: str
    citations: list[Citation]
    history: list[str]
    abstained: bool
    cost_usd: float = 0.0  # what this answer's model calls cost; the calling run charges it to its budget


class _Quote(BaseModel):
    id: str = Field(description="The evidence id the quote is copied from, e.g. 'E2'.")
    text: str = Field(description="A sentence copied word for word from that evidence.")


class _Draft(BaseModel):
    answer: str = Field(description="The answer, citing evidence ids like [E1].")
    cited: list[str] = Field(default_factory=list, description="Evidence ids cited, e.g. ['E1', 'E3'].")
    abstain: bool = Field(default=False, description="True when the evidence does not answer the question.")
    quotes: list[_Quote] = Field(default_factory=list,
                                 description="For each cited id, the sentence(s) copied word for word that support it.")


QUOTE_RULE = """
8. Before answering, copy into `quotes` the sentence or sentences that support each claim, word for word
   from the evidence, each with the id it comes from. Cite an id only if you quoted it. A citation whose
   quote is not found in that evidence is removed.
"""
MIN_QUOTE = 12  # characters of a quote fragment, after normalising; shorter fragments prove nothing
_SPACE = re.compile(r"\s+")
_ELLIPSIS = re.compile(r"\.\.\.|…")


def _norm(text: str) -> str:
    return _SPACE.sub(" ", html.unescape(text)).strip().strip("\"'“”").casefold()


def quote_found(quote: str, evidence_text: str) -> bool:
    """Every fragment of the quote (split at ellipses) occurs in the evidence, whitespace and case aside."""
    haystack = _norm(evidence_text)
    fragments = [f.strip(" .,;:") for f in _ELLIPSIS.split(_norm(quote))]
    fragments = [f for f in fragments if f]
    return bool(fragments) and sum(map(len, fragments)) >= MIN_QUOTE and all(f in haystack for f in fragments)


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
        parts.append(f"<evidence {attr_text}>\n{html.escape(clean_untrusted(r.chunk.text), quote=False)}\n</evidence>")
    return "\n".join(parts)


def compose_answer(question: str, evidence: ResolvedEvidence, *, model, as_of: str | None = None,
                   verify_quotes: bool = False) -> KnowledgeAnswer:
    if not evidence.chunks:
        return KnowledgeAnswer(answer=NO_EVIDENCE, citations=[], history=list(evidence.notes), abstained=True)
    history = "\n".join(f"- {n}" for n in evidence.notes) or "- none"
    user = (f"Question: {question}\nAs of: {as_of or 'latest'}\n\nHistory notes:\n{history}\n\n"
            f"Evidence:\n{evidence_block(evidence)}")
    system = load_prompt() + (QUOTE_RULE if verify_quotes else "")
    draft: _Draft = model.with_structured_output(_Draft).invoke([("system", system), ("human", user)])
    by_id = {f"E{i}": r for i, r in enumerate(evidence.chunks, 1)}
    ids = [c for c in dict.fromkeys(c.strip("[] ") for c in draft.cited) if c in by_id]
    if verify_quotes:
        ids = [c for c in ids
               if any(q.id.strip("[] ") == c and quote_found(q.text, by_id[c].chunk.text) for q in draft.quotes)]
    cited = [by_id[c] for c in ids]
    if draft.abstain or not cited:
        return KnowledgeAnswer(answer=draft.answer or NO_EVIDENCE, citations=[], history=list(evidence.notes),
                               abstained=True)
    return KnowledgeAnswer(answer=draft.answer, citations=[citation_for(r, None) for r in cited],
                           history=list(evidence.notes), abstained=False)
