"""Text -> (dense, sparse) vectors for hybrid retrieval."""

from pathlib import Path
from typing import Protocol, runtime_checkable

Dense = list[float]
Sparse = dict[int, float]


@runtime_checkable
class Embedder(Protocol):
    dim: int

    def encode(self, texts: list[str]) -> list[tuple[Dense, Sparse]]: ...


class BGEM3Embedder:
    """BAAI/bge-m3 on CPU (fp32): 1024-d dense vectors plus lexical (sparse) weights."""

    dim = 1024

    def __init__(self, model: str = "BAAI/bge-m3", *, model_dir: Path | None = None, batch_size: int = 8) -> None:
        from FlagEmbedding import BGEM3FlagModel

        self.batch_size = batch_size
        self._model = BGEM3FlagModel(model, use_fp16=False, devices="cpu",
                                     cache_dir=str(model_dir) if model_dir else None)

    def encode(self, texts: list[str]) -> list[tuple[Dense, Sparse]]:
        if not texts:
            return []
        out = self._model.encode(texts, batch_size=self.batch_size, return_dense=True, return_sparse=True)
        return [([float(x) for x in dense], {int(k): float(v) for k, v in weights.items()})
                for dense, weights in zip(out["dense_vecs"], out["lexical_weights"], strict=True)]


def embedder_from_settings(settings) -> BGEM3Embedder:
    r = settings.retrieval
    return BGEM3Embedder(r.embedding_model, model_dir=settings.models_dir, batch_size=r.embed_batch_size)
