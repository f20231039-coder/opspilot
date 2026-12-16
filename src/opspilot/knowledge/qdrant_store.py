"""Tenant-scoped hybrid index in Qdrant: one collection per tenant (`kb_<tenant>`).

Each point holds a chunk's dense and sparse vectors and a payload with the chunk, its document
and flat filter fields. Validity is stored as day ordinals so a range filter can test
`valid_from_ord <= as_of < valid_to_ord`; an open end is OPEN_ORDINAL.
"""

import uuid
from collections.abc import Iterable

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
    settings.qdrant_path.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(settings.qdrant_path))


def _ensure(client: QdrantClient, name: str, dim: int) -> None:
    if client.collection_exists(name):
        return
    client.create_collection(
        name,
        vectors_config={DENSE: models.VectorParams(size=dim, distance=models.Distance.COSINE)},
        sparse_vectors_config={SPARSE: models.SparseVectorParams()},
    )


def payload(chunk: Chunk, doc: Document) -> dict:
    return {
        "chunk": chunk.model_dump(mode="json"),
        "document": doc.model_dump(mode="json"),
        "tenant": chunk.tenant,
        "doc_id": doc.doc_id,
        "kind": chunk.kind,
        "doc_kind": str(doc.kind),
        "status": str(doc.status),
        "version": doc.version,
        "source": doc.source,
        "topics": list(doc.topics),
        "valid_from_ord": doc.valid_from.toordinal() if doc.valid_from else 0,
        "valid_to_ord": doc.valid_to.toordinal() if doc.valid_to else OPEN_ORDINAL,
    }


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
        vectors = embedder.encode([f"{c.header}\n{c.text}" for c, _ in batch])
        client.upsert(name, points=[
            models.PointStruct(
                id=point_id(tenant, c.chunk_id),
                vector={DENSE: dense, SPARSE: models.SparseVector(indices=list(sparse), values=list(sparse.values()))},
                payload=payload(c, d))
            for (c, d), (dense, sparse) in zip(batch, vectors, strict=True)])
    return len(items)


def delete_tenant(client: QdrantClient, tenant: str) -> None:
    name = collection_for(tenant)
    if client.collection_exists(name):
        client.delete_collection(name)
