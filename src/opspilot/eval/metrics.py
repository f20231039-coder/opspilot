"""Deterministic knowledge metrics (no LLM judge).

outdated_answer_rate  trap + as_of items whose citations include a document not valid at as_of
citation_accuracy     answered, in-scope items whose citations are all gold documents or valid
                      replacements of a gold document
abstention_recall     out_of_scope items the system declined to answer
latency_p50, cost_per_query
"""

import statistics
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from pydantic import BaseModel

from opspilot.eval.golden import GoldenItem


class EvalRow(BaseModel):
    id: str
    system: str
    answer: str
    cited_doc_ids: list[str]
    abstained: bool
    latency_s: float
    cost_usd: float = 0.0


class VersionOracle(Protocol):
    def is_valid(self, tenant: str, doc_id: str, as_of: date) -> bool: ...

    def replacements(self, tenant: str, doc_id: str, as_of: date) -> list[str]: ...

    def as_of(self, tenant: str, raw: str | None) -> date:
        """The date a golden as_of means (ISO date or version label); latest = today."""
        ...


@dataclass(frozen=True)
class Metrics:
    answered: int
    outdated_answer_rate: float | None
    citation_accuracy: float | None
    abstention_recall: float | None
    latency_p50: float | None
    cost_per_query: float | None


def _ratio(hits: int, total: int) -> float | None:
    return hits / total if total else None


def compute_metrics(rows: list[EvalRow], items: list[GoldenItem], oracle: VersionOracle) -> Metrics:
    by_id = {i.id: i for i in items}
    pairs = [(r, by_id[r.id]) for r in rows if r.id in by_id]
    dated = [(r, i) for r, i in pairs if i.category in ("trap", "as_of")]
    outdated = sum(any(not oracle.is_valid(i.tenant, d, oracle.as_of(i.tenant, i.as_of)) for d in r.cited_doc_ids) for r, i in dated)
    scored = [(r, i) for r, i in pairs if i.category != "out_of_scope" and not r.abstained and r.cited_doc_ids]
    accurate = 0
    for r, i in scored:
        allowed = set(i.gold_doc_ids)
        for gold in i.gold_doc_ids:
            allowed.update(oracle.replacements(i.tenant, gold, oracle.as_of(i.tenant, i.as_of)))
        accurate += set(r.cited_doc_ids) <= allowed
    oos = [(r, i) for r, i in pairs if i.category == "out_of_scope"]
    latencies = [r.latency_s for r, _ in pairs]
    return Metrics(
        answered=len(pairs),
        outdated_answer_rate=_ratio(outdated, len(dated)),
        citation_accuracy=_ratio(accurate, len(scored)),
        abstention_recall=_ratio(sum(r.abstained for r, _ in oos), len(oos)),
        latency_p50=statistics.median(latencies) if latencies else None,
        cost_per_query=round(sum(r.cost_usd for r, _ in pairs) / len(pairs), 6) if pairs else None,
    )
