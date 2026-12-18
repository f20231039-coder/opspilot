"""Hybrid retrieval over one tenant's index: dense + sparse prefetch, RRF fusion, validity filter,
optional cross-encoder rerank.

A document is valid on day `as_of` when valid_from <= as_of < valid_to (half-open; an open end is
stored as OPEN_ORDINAL). `as_of=None` means no date filter.
"""

from dataclasses import dataclass
from datetime import date

from qdrant_client import QdrantClient, models

from opspilot.common.contracts import Chunk, Document
from opspilot.knowledge.embed import Embedder
from opspilot.knowledge.qdrant_store import DENSE, SPARSE, collection_for
from opspilot.knowledge.rerank import Reranker


class IndexNotBuilt(LookupError):
    """The tenant has no index yet."""


@dataclass(frozen=True)
class Filters:
    kinds: list[str] | None = None     # document kinds, e.g. ["doc_page", "migration_guide"]
    topics: list[str] | None = None
    versions: list[str] | None = None  # e.g. ["1.10"]


@dataclass(frozen=True)
class SearchResult:
    chunk: Chunk
    document: Document
    score: float


def _match_any(key: str, values: list[str]) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchAny(any=list(values)))


def build_filter(tenant: str, *, as_of: date | None, filters: Filters | None, doc_ids: list[str] | None,
                 include_superseded: bool) -> models.Filter:
    must: list[models.Condition] = [models.FieldCondition(key="tenant", match=models.MatchValue(value=tenant))]
    if as_of is not None and not include_superseded:
        day = as_of.toordinal()
        must += [models.FieldCondition(key="valid_from_ord", range=models.Range(lte=day)),
                 models.FieldCondition(key="valid_to_ord", range=models.Range(gt=day))]
    if filters:
        for key, values in (("doc_kind", filters.kinds), ("topics", filters.topics), ("version", filters.versions)):
            if values:
                must.append(_match_any(key, values))
    if doc_ids is not None:
        must.append(_match_any("doc_id", doc_ids))
    return models.Filter(must=must)


class HybridRetriever:
    def __init__(self, client: QdrantClient, embedder: Embedder, reranker: Reranker | None = None, *,
                 candidates: int = 30, rerank_top: int | None = None) -> None:
        self.client = client
        self.embedder = embedder
        self.reranker = reranker
        self.candidates = candidates
        # rerank only the first N fused candidates (None = all); a reranker may bring its own N
        self.rerank_top = rerank_top if rerank_top is not None else getattr(reranker, "top", None)

    def search(self, query: str, *, tenant: str, as_of: date | None, k: int = 8, filters: Filters | None = None,
               doc_ids: list[str] | None = None, include_superseded: bool = False) -> list[SearchResult]:
        name = collection_for(tenant)
        if not self.client.collection_exists(name):
            raise IndexNotBuilt(f"{tenant} has no search index yet; run its ingest with the index step")
        if doc_ids is not None and not doc_ids:
            return []
        where = build_filter(tenant, as_of=as_of, filters=filters, doc_ids=doc_ids,
                             include_superseded=include_superseded)
        [(dense, sparse)] = self.embedder.encode([query])
        limit = max(self.candidates, k)
        points = self.client.query_points(
            name,
            prefetch=[
                models.Prefetch(query=dense, using=DENSE, limit=limit, filter=where),
                models.Prefetch(query=models.SparseVector(indices=list(sparse), values=list(sparse.values())),
                                using=SPARSE, limit=limit, filter=where),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            limit=limit,
            with_payload=True,
        ).points
        results = [SearchResult(Chunk.model_validate(p.payload["chunk"]),
                                Document.model_validate(p.payload["document"]), float(p.score))
                   for p in points]
        results = [r for r in results if r.chunk.tenant == tenant == r.document.tenant]  # never cross tenants
        if self.reranker and results:
            head, tail = (results[:self.rerank_top], results[self.rerank_top:]) if self.rerank_top else (results, [])
            scores = self.reranker.score(query, [f"{r.chunk.header}\n{r.chunk.text}" for r in head])
            head = [SearchResult(r.chunk, r.document, float(s)) for r, s in zip(head, scores, strict=True)]
            head.sort(key=lambda r: r.score, reverse=True)
            results = head + tail
        return results[:k]
