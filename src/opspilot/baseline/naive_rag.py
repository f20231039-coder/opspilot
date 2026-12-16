"""Naive RAG: dense vectors only, top-k, no dates, no version graph — the floor to beat."""

from qdrant_client import QdrantClient, models

from opspilot.common.contracts import Chunk, Document
from opspilot.knowledge.embed import Embedder
from opspilot.knowledge.qdrant_store import DENSE, collection_for
from opspilot.knowledge.retriever import IndexNotBuilt, SearchResult


def dense_search(client: QdrantClient, embedder: Embedder, query: str, *, tenant: str, k: int = 5) -> list[SearchResult]:
    name = collection_for(tenant)
    if not client.collection_exists(name):
        raise IndexNotBuilt(f"{tenant} has no search index yet; run its ingest with the index step")
    [(dense, _)] = embedder.encode([query])
    points = client.query_points(
        name, query=dense, using=DENSE, limit=k, with_payload=True,
        query_filter=models.Filter(must=[models.FieldCondition(key="tenant", match=models.MatchValue(value=tenant))]),
    ).points
    return [SearchResult(Chunk.model_validate(p.payload["chunk"]), Document.model_validate(p.payload["document"]),
                         float(p.score)) for p in points]
