"""Lower-confidence edges found in running text (regex). LLM extraction comes later (P2, deferred)."""

import re

from opspilot.common.contracts import Document, EdgeMethod, EdgeType
from opspilot.ingest.adapters.rbi_slice.ref_number import extract_ref_numbers
from opspilot.ingest.parse.blocks import ParsedDoc
from opspilot.knowledge.version_graph.raw_edges import RawEdge

CONFIDENCE = 0.7
_ACTIONS: list[tuple[EdgeType, re.Pattern]] = [
    (EdgeType.repeals, re.compile(r"\b(repeal(?:ed|s)?|rescind(?:ed|s)?)\b", re.IGNORECASE)),
    (EdgeType.withdraws, re.compile(r"\bwithdra(?:wn|ws?)\b", re.IGNORECASE)),
    (EdgeType.supersedes, re.compile(r"\bsupersed(?:ed|es)\b", re.IGNORECASE)),
    (EdgeType.amends, re.compile(r"\b(amend(?:ed|s)?|substituted|modified|inserted)\b", re.IGNORECASE)),
]
_SENTENCE = re.compile(r"(?<=[.;:])\s+(?=[A-Z(\d])")
_STRENGTH = {EdgeType.references: 0}  # any action edge outranks a plain reference


def text_edges(parsed: ParsedDoc, source: Document) -> list[RawEdge]:
    own = {r.replace(" ", "").lower() for r in source.refs}
    best: dict[str, RawEdge] = {}
    for block in parsed.blocks:
        for sentence in _SENTENCE.split(block.text):
            refs = [r for r in extract_ref_numbers(sentence)
                    if r.normalized.replace(" ", "").lower() not in own]
            if not refs:
                continue
            edge_type = next((t for t, pattern in _ACTIONS if pattern.search(sentence)),
                             EdgeType.references)
            for ref in refs:
                current = best.get(ref.normalized)
                if current is not None and _STRENGTH.get(edge_type, 1) <= _STRENGTH.get(current.type, 1):
                    continue
                best[ref.normalized] = RawEdge(
                    tenant=source.tenant, source_doc=source.doc_id, type=edge_type,
                    target_ref=ref.normalized,
                    effective_date=source.issue_date if edge_type is not EdgeType.references else None,
                    evidence_text=sentence[:400], method=EdgeMethod.regex, confidence=CONFIDENCE,
                )
    return list(best.values())
