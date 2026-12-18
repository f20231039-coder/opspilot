"""Tenant-scoped hybrid index in Qdrant: one collection per tenant (`kb_<tenant>`).

Each point holds a chunk's dense and sparse vectors and a payload with the chunk, its document
and flat filter fields. Validity is stored as day ordinals so a range filter can test
`valid_from_ord <= as_of < valid_to_ord`; an open end is OPEN_ORDINAL.
"""

import uuid
from collections.abc import Iterable
from pathlib import Path

from qdrant_client import QdrantClient, models

from opspilot.common.contracts import Chunk, Document
from opspilot.knowledge.embed import Embedder

OPEN_ORDINAL = 999999  # valid_to of a document still in force (year ~2738)
DENSE, SPARSE = "dense", "sparse"
_NAMESPACE = uuid.UUID("5b0f2d5e-6c1a-4b5e-9d0e-0b7f3c2a9e41")
UPSERT_BATCH = 64


def collection_for(tenant: str) -> str:
    return f"kb_{tenant}"


def point_id(tenant: str, chunk_id: str) -> str:
    return str(uuid.uuid5(_NAMESPACE, f"{tenant}/{chunk_id}"))


def open_client(settings) -> QdrantClient:
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url)
    settings.qdrant_dir.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(settings.qdrant_dir))


_shared: dict[str, QdrantClient] = {}


def shared_client(settings) -> QdrantClient:
    """One client per Qdrant location for the whole process (embedded Qdrant locks its folder per client),
    so every tenant runtime in the API shares it."""
    key = settings.qdrant_url or str(Path(settings.qdrant_dir).resolve())
    if key not in _shared:
        _shared[key] = open_client(settings)
    return _shared[key]


def _ensure(client: QdrantClient, name: str, dim: int) -> None:
    if client.collection_exists(name):
        return
    client.create_collection(
        name,
        vectors_config={DENSE: models.VectorParams(size=dim, distance=models.Distance.COSINE)},
        sparse_vectors_config={SPARSE: models.SparseVectorParams()},
    )


def document_payload(doc: Document) -> dict:
    """The payload fields that come from a document (and change when its validity does)."""
    return {
        "document": doc.model_dump(mode="json"),
        "doc_id": doc.doc_id,
        "doc_kind": str(doc.kind),
        "status": str(doc.status),
        "version": doc.version,
        "source": doc.source,
        "topics": list(doc.topics),
        "valid_from_ord": doc.valid_from.toordinal() if doc.valid_from else 0,
        "valid_to_ord": doc.valid_to.toordinal() if doc.valid_to else OPEN_ORDINAL,
    }


def payload(chunk: Chunk, doc: Document) -> dict:
    return {"chunk": chunk.model_dump(mode="json"), "tenant": chunk.tenant, "kind": chunk.kind,
            **document_payload(doc)}


def index_chunks(client: QdrantClient, embedder: Embedder, tenant: str,
                 items: Iterable[tuple[Chunk, Document]]) -> int:
    """Upsert chunks into the tenant's collection (idempotent: ids derive from tenant and chunk_id)."""
    items = list(items)
    foreign = {c.tenant for c, _ in items} | {d.tenant for _, d in items}
    foreign.discard(tenant)
    if foreign:
        raise ValueError(f"items of {', '.join(sorted(foreign))} cannot go into the index of {tenant}")
    name = collection_for(tenant)
    _ensure(client, name, embedder.dim)
    for start in range(0, len(items), UPSERT_BATCH):
        batch = items[start:start + UPSERT_BATCH]
        vectors = embedder.encode([embed_text(c) for c, _ in batch])
        client.upsert(name, points=[
            models.PointStruct(
                id=point_id(tenant, c.chunk_id),
                vector={DENSE: dense, SPARSE: models.SparseVector(indices=list(sparse), values=list(sparse.values()))},
                payload=payload(c, d))
            for (c, d), (dense, sparse) in zip(batch, vectors, strict=True)])
    return len(items)


def refresh_validity(client: QdrantClient, tenant: str, documents: dict[str, Document]) -> int:
    """Rewrite the document fields (validity, status, ...) of already-indexed chunks, without
    re-embedding: a graph fix must reach search. Returns how many indexed documents were updated."""
    name = collection_for(tenant)
    if not client.collection_exists(name):
        return 0
    indexed: set[str] = set()
    offset = None
    while True:
        points, offset = client.scroll(name, limit=1024, offset=offset, with_payload=["doc_id"], with_vectors=False)
        indexed.update(p.payload["doc_id"] for p in points)
        if offset is None:
            break
    for doc_id in sorted(indexed & set(documents)):
        where = models.Filter(must=[models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))])
        client.set_payload(name, payload=document_payload(documents[doc_id]), points=where)
    return len(indexed & set(documents))


def embed_text(chunk: Chunk) -> str:
    """What a chunk is embedded from: header, optional context, text."""
    return "\n".join(x for x in (chunk.header, chunk.context, chunk.text) if x)


def _indexed(client: QdrantClient, name: str) -> dict[str, str]:
    """point id -> the text it was embedded from (read back from the payload)."""
    out: dict[str, str] = {}
    offset = None
    while True:
        points, offset = client.scroll(name, limit=1024, offset=offset, with_payload=["chunk"], with_vectors=False)
        for p in points:
            out[str(p.id)] = embed_text(Chunk.model_validate(p.payload["chunk"]))
        if offset is None:
            return out


def sync_chunks(client: QdrantClient, embedder: Embedder, tenant: str,
                items: Iterable[tuple[Chunk, Document]]) -> tuple[int, int, int]:
    """Make the tenant's collection hold exactly `items`, embedding only new or changed chunks.

    Returns (embedded, removed, kept). Kept chunks get their document fields refreshed.
    """
    items = list(items)
    name = collection_for(tenant)
    existing = _indexed(client, name) if client.collection_exists(name) else {}
    wanted = {point_id(tenant, c.chunk_id): (c, d) for c, d in items}
    changed = [(c, d) for pid, (c, d) in wanted.items() if existing.get(pid) != embed_text(c)]
    stale = [pid for pid in existing if pid not in wanted]
    if changed:
        index_chunks(client, embedder, tenant, changed)
    if stale:
        client.delete(name, points_selector=models.PointIdsList(points=stale))
    kept = {d.doc_id: d for pid, (c, d) in wanted.items() if existing.get(pid) == embed_text(c)}
    if kept:
        refresh_validity(client, tenant, kept)
    return len(changed), len(stale), len(wanted) - len(changed)


def delete_tenant(client: QdrantClient, tenant: str) -> None:
    name = collection_for(tenant)
    if client.collection_exists(name):
        client.delete_collection(name)
