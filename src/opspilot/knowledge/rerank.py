"""Cross-encoder reranking of retrieval candidates."""

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class Reranker(Protocol):
    def score(self, query: str, texts: list[str]) -> list[float]: ...


class CrossEncoderReranker:
    """A sentence-transformers cross-encoder on CPU (bge-reranker or gte-multilingual-reranker)."""

    def __init__(self, model: str = "Alibaba-NLP/gte-multilingual-reranker-base", *,
                 model_dir: Path | None = None, max_length: int = 512) -> None:
        from sentence_transformers import CrossEncoder

        self._model = CrossEncoder(model, device="cpu", max_length=max_length, trust_remote_code=True,
                                   cache_folder=str(model_dir) if model_dir else None)

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        return [float(s) for s in self._model.predict([(query, t) for t in texts], batch_size=16)]


BGEReranker = CrossEncoderReranker  # the plan's name; the model comes from settings


class M3Rescorer:
    """BGE-M3's own query-passage score: a weighted sum of its dense, sparse (lexical) and multi-vector
    (ColBERT, token-level) scores, computed on the fly for the candidates (the multi-vectors are not
    stored: ~4 GB for tenant_a). Reuses the embedder's loaded model, so no extra download or memory."""

    def __init__(self, model, *, weights: tuple[float, float, float] = (0.4, 0.2, 0.4), max_length: int = 512,
                 batch_size: int = 8, top: int | None = None) -> None:
        self.model, self.weights, self.max_length, self.batch_size = model, weights, max_length, batch_size
        self.top = top  # how many fused candidates to rescore (the retriever reads it)

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        out = self.model.compute_score([(query, t) for t in texts], weights_for_different_modes=list(self.weights),
                                       max_passage_length=self.max_length, batch_size=self.batch_size)
        return [float(s) for s in out["colbert+sparse+dense"]]


def reranker_from_settings(settings, *, embedder=None):
    """The configured reranker, or None when reranking is off (retrieval keeps the fused order).

    `retrieval.multivector_candidates` (plan Q3) selects BGE-M3 multi-vector rescoring on the embedder's model."""
    if settings.retrieval.multivector_candidates and embedder is not None:
        return M3Rescorer(embedder._model, max_length=settings.retrieval.reranker_max_length,
                          top=settings.retrieval.multivector_candidates)
    if not settings.retrieval.reranker_model:
        return None
    return CrossEncoderReranker(settings.retrieval.reranker_model, model_dir=settings.models_dir,
                                max_length=settings.retrieval.reranker_max_length)
