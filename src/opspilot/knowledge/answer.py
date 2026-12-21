"""Version-resolved evidence -> a cited answer (or an abstention) from a chat model."""

import html
import re
from functools import cache
from importlib import resources
from typing import Literal

from pydantic import BaseModel, Field

from opspilot.common.contracts import Citation
from opspilot.common.cost import CostCapExceeded
from opspilot.knowledge.resolve import ResolvedEvidence, citation_for, status_note
from opspilot.knowledge.retriever import SearchResult
from opspilot.security.scan import clean_untrusted


class KnowledgeAnswer(BaseModel):
    answer: str
    citations: list[Citation]
    history: list[str]
    abstained: bool
    # set when the first model declined and a second model was asked: it answered, also declined, or failed
    second_opinion: Literal["used", "declined", "failed"] | None = None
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


class _CoveredDraft(BaseModel):
    answer: str = Field(description="The answer, citing evidence ids like [E1].")
    cited: list[str] = Field(default_factory=list, description="Evidence ids cited, e.g. ['E1', 'E3'].")
    coverage: Literal["full", "partial", "none"] = Field(
        description='"full": the evidence answers the question; "partial": it answers part of it; '
                    '"none": no evidence piece bears on the question.')
    quotes: list[_Quote] = Field(default_factory=list,
                                 description="For each cited id, the sentence(s) copied word for word that support it.")


# The yes/no decline rule of knowledge_answer.md, and its replacement when partial answers are switched on
ABSTAIN_RULE = '6. If the evidence does not answer the question, set `abstain` to true and say briefly what is\n   missing. Do not guess and do not answer from general knowledge.\n'
PARTIAL_RULE = (
    '6. Set `coverage`. "full": the evidence answers the question. "partial": it answers part of it; answer\n'
    "   that part with citations and say in one sentence what the evidence does not cover. \"none\": no\n"
    "   evidence piece bears on the question; say briefly what is missing. Do not guess and do not answer\n"
    "   from general knowledge.\n")
ABSTAIN_RETURN = 'Return `answer` (the text, with [E…] citations), `cited` (the ids you cited) and `abstain`.'
PARTIAL_RETURN = ABSTAIN_RETURN.replace("`abstain`", "`coverage`")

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


@cache
def partial_prompt() -> str:
    """knowledge_answer.md with three-way coverage in place of the yes/no decline."""
    text = load_prompt()
    for old, new in ((ABSTAIN_RULE, PARTIAL_RULE), (ABSTAIN_RETURN, PARTIAL_RETURN)):
        if old not in text:
            raise RuntimeError("knowledge_answer.md changed: update ABSTAIN_RULE / ABSTAIN_RETURN in answer.py")
        text = text.replace(old, new)
    return text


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
                   verify_quotes: bool = False, partial_answers: bool = False, second=None) -> KnowledgeAnswer:
    """Write a cited answer from the evidence, or decline.

    partial_answers: three-way coverage (full / partial / none) instead of a yes/no decline, so an answer to
    part of the question is given with its gap stated. second: a model asked the same prompt when the first
    declines; its answer is used if it cites the evidence. A failing second model leaves the decline standing.
    """
    if not evidence.chunks:
        return KnowledgeAnswer(answer=NO_EVIDENCE, citations=[], history=list(evidence.notes), abstained=True)
    history = "\n".join(f"- {n}" for n in evidence.notes) or "- none"
    user = (f"Question: {question}\nAs of: {as_of or 'latest'}\n\nHistory notes:\n{history}\n\n"
            f"Evidence:\n{evidence_block(evidence)}")
    system = (partial_prompt() if partial_answers else load_prompt()) + (QUOTE_RULE if verify_quotes else "")
    messages = [("system", system), ("human", user)]
    schema = _CoveredDraft if partial_answers else _Draft
    by_id = {f"E{i}": r for i, r in enumerate(evidence.chunks, 1)}

    def attempt(m) -> tuple[BaseModel, list[SearchResult]]:
        draft = m.with_structured_output(schema).invoke(messages)
        ids = [c for c in dict.fromkeys(c.strip("[] ") for c in draft.cited) if c in by_id]
        if verify_quotes:
            ids = [c for c in ids
                   if any(q.id.strip("[] ") == c and quote_found(q.text, by_id[c].chunk.text) for q in draft.quotes)]
        declined = draft.coverage == "none" if partial_answers else draft.abstain
        return draft, [] if declined else [by_id[c] for c in ids]

    draft, cited = attempt(model)
    opinion = None
    if not cited and second is not None:
        try:
            again, again_cited = attempt(second)
        except CostCapExceeded:
            raise
        except Exception:  # noqa: BLE001 - an unavailable second model leaves the first decline standing
            opinion = "failed"
        else:
            opinion = "used" if again_cited else "declined"
            if again_cited:
                draft, cited = again, again_cited
    if not cited:
        return KnowledgeAnswer(answer=draft.answer or NO_EVIDENCE, citations=[], history=list(evidence.notes),
                               abstained=True, second_opinion=opinion)
    return KnowledgeAnswer(answer=draft.answer, citations=[citation_for(r, None) for r in cited],
                           history=list(evidence.notes), abstained=False, second_opinion=opinion)
