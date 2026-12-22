"""Deterministic knowledge metrics (no LLM judge).

outdated_answer_rate  trap + as_of items whose citations include a document not valid at as_of
citation_accuracy     answered, in-scope items whose citations are all gold documents or valid
                      replacements of a gold document
abstention_recall     out_of_scope items the system declined to answer
latency_p50, cost_per_query
"""

import math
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
    evidence_doc_ids: list[str] = []  # ranked documents the answer was written from (retrieval metrics)
    second_opinion: str | None = None  # the first model declined: "used" / "declined" / "failed" (fix 4)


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
    strict_accuracy: float | None = None  # in-scope items right (see fully_right; declines count as misses)


def _ratio(hits: int, total: int) -> float | None:
    return hits / total if total else None


def allowed_docs(item: GoldenItem, oracle: VersionOracle) -> list[set[str]]:
    """One group per gold document: the document and its valid replacements at the item's as_of."""
    day = oracle.as_of(item.tenant, item.as_of)
    return [{g, *oracle.replacements(item.tenant, g, day)} for g in item.gold_doc_ids]


def fully_right(row: EvalRow, item: GoldenItem, oracle: VersionOracle) -> bool:
    """Right: answered, cites at least one gold document (or a valid replacement), and cites nothing that is
    outdated at the item's as_of. Extra pages that are still valid do not count against it. (Adopted
    2026-12-22; until then every cited page had to be on the gold list, which penalised a correct second page.)"""
    if row.abstained or not row.cited_doc_ids:
        return False
    allowed = set().union(*allowed_docs(item, oracle)) if item.gold_doc_ids else set()
    day = oracle.as_of(item.tenant, item.as_of)
    return bool(set(row.cited_doc_ids) & allowed) and all(oracle.is_valid(item.tenant, d, day) for d in row.cited_doc_ids)


def _ranked(ids: list[str]) -> list[str]:
    return list(dict.fromkeys(ids))


def _retrieval_item(row: EvalRow, item: GoldenItem, oracle: VersionOracle) -> tuple[float, float, float, float]:
    """(hit@5, reciprocal rank, recall@5, nDCG@5) for one item."""
    groups = allowed_docs(item, oracle)
    ranked = _ranked(row.evidence_doc_ids)
    relevant = set().union(*groups)
    rr = next((1 / n for n, d in enumerate(ranked, 1) if d in relevant), 0.0)
    top = ranked[:5]
    covered = [g for g in groups if g & set(top)]
    credited: list[set[str]] = []
    dcg = 0.0
    for n, d in enumerate(top, 1):
        group = next((g for g in groups if d in g and g not in credited), None)
        if group is not None:
            credited.append(group)
            dcg += 1 / math.log2(n + 1)
    ideal = sum(1 / math.log2(n + 1) for n in range(1, min(len(groups), 5) + 1))
    return float(bool(covered)), rr, len(covered) / len(groups), dcg / ideal if ideal else 0.0


@dataclass(frozen=True)
class RetrievalMetrics:
    items: int
    hit_at_5: float
    mrr: float
    recall_at_5: float
    ndcg_at_5: float


def _scored(items: list[GoldenItem]) -> list[GoldenItem]:
    return [i for i in items if i.category != "out_of_scope" and i.gold_doc_ids]


def retrieval_metrics(rows: list[EvalRow], items: list[GoldenItem], oracle: VersionOracle) -> RetrievalMetrics | None:
    """Over in-scope items; None when the run recorded no evidence (older runs)."""
    if not any(r.evidence_doc_ids for r in rows):
        return None
    by_id = {r.id: r for r in rows}
    scores = [_retrieval_item(by_id[i.id], i, oracle) for i in _scored(items) if i.id in by_id]
    if not scores:
        return None
    hit, rr, rec, ndcg = (sum(s[k] for s in scores) / len(scores) for k in range(4))
    return RetrievalMetrics(items=len(scores), hit_at_5=hit, mrr=rr, recall_at_5=rec, ndcg_at_5=ndcg)


def item_scores(rows: list[EvalRow], items: list[GoldenItem], oracle: VersionOracle, metric: str) -> dict[str, float]:
    """Per-item scores for paired comparison: strict (0/1), hit5 (0/1) or mrr, over in-scope items."""
    by_id = {r.id: r for r in rows}
    out = {}
    for i in items:
        if i.category == "out_of_scope" or i.id not in by_id:
            continue
        r = by_id[i.id]
        if metric == "strict":
            out[i.id] = float(fully_right(r, i, oracle))
        elif i.gold_doc_ids:
            hit, rr, _, _ = _retrieval_item(r, i, oracle)
            out[i.id] = hit if metric == "hit5" else rr
    return out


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
    in_scope = [(r, i) for r, i in pairs if i.category != "out_of_scope"]
    latencies = [r.latency_s for r, _ in pairs]
    return Metrics(
        answered=len(pairs),
        outdated_answer_rate=_ratio(outdated, len(dated)),
        citation_accuracy=_ratio(accurate, len(scored)),
        abstention_recall=_ratio(sum(r.abstained for r, _ in oos), len(oos)),
        latency_p50=statistics.median(latencies) if latencies else None,
        cost_per_query=round(sum(r.cost_usd for r, _ in pairs) / len(pairs), 6) if pairs else None,
        strict_accuracy=_ratio(sum(fully_right(r, i, oracle) for r, i in in_scope), len(in_scope)),
    )
