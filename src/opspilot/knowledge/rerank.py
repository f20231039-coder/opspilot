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


def reranker_from_settings(settings) -> CrossEncoderReranker | None:
    """The configured cross-encoder, or None when reranking is off (retrieval keeps the fused order)."""
    if not settings.retrieval.reranker_model:
        return None
    return CrossEncoderReranker(settings.retrieval.reranker_model, model_dir=settings.models_dir,
                                max_length=settings.retrieval.reranker_max_length)
